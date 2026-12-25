#!/usr/bin/env python3
"""Single DualSense Bluetooth to local USB/IP bridge. Python 3.12, Linux."""
import argparse
import asyncio
import contextlib
from collections import deque
import fcntl
import math
import json
import os
from pathlib import Path
import signal
import socket
import stat
import struct
import subprocess
import time
import zlib

ROOT = Path(__file__).resolve().parent
VHCI = Path('/sys/devices/platform/vhci_hcd.0')
HID = Path('/sys/bus/hid/devices')


def descriptor(name):
    return (ROOT / 'descriptors' / (name + '.bin')).read_bytes()


def string(s):
    data = s.encode('utf-16le')
    return bytes([len(data)+2, 3]) + data


DESC = {0x100: descriptor('device'), 0x200: descriptor('configuration'),
        0x300: bytes.fromhex('04030904'), 0x301: string('Sony Interactive Entertainment'),
        0x302: string('DualSense Wireless Controller'), 0x2100: descriptor('hid'),
        0x2200: descriptor('hid_report')}


def seal(data, size, seq):
    buf = bytearray(size)
    buf[:len(data)] = data
    buf[1] = (seq & 15) << 4
    struct.pack_into('<I', buf, size-4, zlib.crc32(b'\xa2' + buf[:-4]))
    return bytes(buf)


def usb_input(b):
    if len(b) == 78 and b[0] == 49 and zlib.crc32(b'\xa1'+b[:-4]) == int.from_bytes(b[-4:], 'little'):
        return b'\x01'+b[2:65]


def features(fd):
    result = {}
    for key, size in ((5, 41), (9, 20), (32, 64)):
        buf = bytearray(size)
        buf[0] = key
        if fcntl.ioctl(fd, 0xc0004807 | size << 16, buf) != size or buf[0] != key:
            raise RuntimeError(f'Invalid feature {key}')
        if key == 9:  # Linux rejects duplicate controller addresses
            buf[6] ^= 2
        result[key] = bytes(buf)
    return result


class Pad:
    def __init__(self, write, reports):
        self.write = write
        self.reports = reports
        self.input = None
        self.pending_input = deque(maxlen=8)
        self.input_ready = asyncio.Event()
        self.last_rx = None
        self.rx_gaps = self.rx_peak = self.sent_inputs = 0
        self.seq = self.counter = self.frames = self.triggers = 0
        self.audio = bytearray()
        self.active = False
        self.rumble_mode = True  # physical pad may retain the last application's mode
        self.rumbling = False
        self.inputs = self.outputs = self.rumble_requests = self.audio_bytes = 0
        self.last_rumble_log = -10.0
        self.alt = {}
        self.controls = {}

    def publish(self, report):
        # Coalesce stick/gyro updates when the radio delivers a burst. Retain
        # transitions of the face buttons, d-pad, shoulders and system buttons.
        now = time.monotonic()
        if self.last_rx is not None:
            gap = now - self.last_rx
            self.rx_gaps += gap > .020
            self.rx_peak = max(self.rx_peak, gap)
        self.last_rx = now
        self.inputs += 1
        self.input = report
        if self.pending_input and self.pending_input[-1][8:11] == report[8:11]:
            self.pending_input[-1] = report
        else:
            self.pending_input.append(report)
        self.input_ready.set()

    async def next_input(self):
        while not self.pending_input:
            self.input_ready.clear()
            await self.input_ready.wait()
        self.sent_inputs += 1
        return self.pending_input.popleft()

    def send(self, data, size):
        packet = seal(data, size, self.seq)
        if self.write(packet) != size:
            raise IOError('Short Bluetooth write')
        self.seq += 1

    def output(self, data):
        if data[:1] == b'\x02' and len(data) > 1:
            self.outputs += 1
            if data[1] & 3 or (len(data) > 39 and data[39] & 4):
                self.rumble_mode = True
                motors = data[3:5]
                self.rumble_requests += bool(any(motors))
                now = time.monotonic()
                if any(motors) and not self.rumbling and now - self.last_rumble_log >= 1:
                    print(f'USB rumble received: right={motors[0]} left={motors[1]}', flush=True)
                    self.last_rumble_log = now
                self.rumbling = any(motors)
            if data[1] & 12:
                self.triggers += 1
                if self.triggers == 1:
                    print('Received a trigger command', flush=True)
            self.send(b'\x31\x00\x10'+data[1:48], 78)

    def pcm(self, data):
        # 512 quad frames -> 32 stereo signed 8-bit samples. Average 16:1.
        self.audio_bytes += len(data)
        self.audio.extend(data)
        while len(self.audio) >= 4096:
            samples = memoryview(self.audio[:4096]).cast('h')
            del self.audio[:4096]
            frame = bytes(min(127, round(sum(samples[i+c:i+64:4])/4096)) & 255
                          for i in range(0, 2048, 64) for c in (2, 3))
            active = any(frame)
            if active or self.active:
                if active and self.rumble_mode:
                    # A zero-strength rumble command still selects motor emulation.
                    # Clear the mode without updating LEDs or adaptive triggers.
                    self.send(b'\x31\x00\x10' + bytes(47), 78)
                    self.rumble_mode = self.rumbling = False
                if active and not self.frames:
                    print('Received rear-channel haptics', flush=True)
                self.send(bytes.fromhex('32009107fe00000000ff') +
                          bytes([self.counter & 255, 0x92, 64])+frame, 142)
                self.counter += 1
                self.frames += active
            self.active = active

    def control(self, setup, data):
        typ, req, val, idx, length = struct.unpack('<BBHHH', setup)
        if typ in (128, 129) and req == 6:
            return DESC.get(val)
        if typ == 128 and req == 8:
            return b'\x01'
        if typ == 129 and req == 10:
            return bytes([self.alt.get(idx, 0)])
        if typ == 1 and req == 11:
            self.alt[idx] = val
            if idx == 1:
                self.audio.clear()
            return b''
        if typ in (0, 1, 2) and req in (1, 3, 5, 9):
            return b''
        if typ in (128, 129, 130) and req == 0:
            return bytes(2)
        if idx == 3:
            if typ == 161 and req == 1:
                return self.input if val == 0x101 else self.reports.get(val & 255)
            if typ == 33 and req == 9:
                if val == 0x202:
                    self.output(data)
                elif val != 0x308:
                    return None
                return b''
            if typ == 33 and req in (10, 11):
                return b''
        if typ in (33, 34) and req == 1:
            self.controls[idx, val] = data
            return b''
        if typ == 162 and req == 129:
            return (48000).to_bytes(3, 'little')
        if typ == 161 and req in (129, 130, 131, 132):
            if req == 129:
                return self.controls.get((idx, val), bytes(length))
            return struct.pack('<h', {130: -16384, 131: 0, 132: 256}[req])
        return None


class Device:
    def __init__(self, pad, writer):
        self.pad, self.writer = pad, writer
        self.pending = {}
        self.deadline = {}

    def reply(self, seq, data=b'', actual=None, iso=b'', status=0):
        self.writer.write(struct.pack('!5Ii4I8x', 3, seq, 0, 0, 0, status,
                          len(data) if actual is None else actual, 0, len(iso)//16, 0)+data+iso)

    async def transfer(self, seq, direction, ep, size, setup, data, packets):
        if ep == 0:
            result = self.pad.control(setup, data)
            if result is not None:
                return self.reply(seq, result[:size] if direction else b'',
                                  None if direction else size)
        elif ep == 3 and not direction:
            self.pad.output(data)
            return self.reply(seq, actual=size)
        elif ep == 4 and direction:
            report = await self.pad.next_input()
            return self.reply(seq, report[:size])
        elif (ep, direction) in ((1, 0), (2, 1)) and packets:
            # At high speed bInterval 4 means 1 ms per audio packet.
            now = time.monotonic()
            end = max(now, self.deadline.get(ep, 0)) + len(packets)*.001
            self.deadline[ep] = end
            await asyncio.sleep(end-time.monotonic())
            iso = bytearray()
            total = 0
            for off, length, _, _ in packets:
                if off+length > size:
                    raise ValueError('Invalid ISO packet')
                used = min(length, 192) if direction else length
                if not direction:
                    self.pad.pcm(data[off:off+used])
                iso.extend(struct.pack('!4I', off, length, used, 0))
                total += used
            return self.reply(seq, bytes(total) if direction else b'', total, iso)
        self.reply(seq, status=-32)

    async def serve(self, reader):
        async with asyncio.TaskGroup() as group:
            while True:
                header = await reader.readexactly(48)
                cmd, seq, _, direction, ep, flags, size, start, count, interval, setup = struct.unpack('!8IiI8s', header)
                if cmd == 2:
                    task = self.pending.get(flags)
                    cancelled = task and task.cancel()
                    self.writer.write(struct.pack('!5Ii24x', 4, seq, 0, 0, 0, -104 if cancelled else 0))
                    continue
                if cmd != 1 or size > 1048576 or not -1 <= count <= 4096:
                    raise ValueError('Unexpected USB/IP header')
                data = b'' if direction else await reader.readexactly(size)
                iso = await reader.readexactly(16*max(0, count))
                packets = list(struct.iter_unpack('!4I', iso))
                t = group.create_task(self.transfer(seq, direction, ep, size, setup, data, packets))
                self.pending[seq] = t
                t.add_done_callback(lambda _, key=seq: self.pending.pop(key, None))
                await self.writer.drain()


def locate():
    pads = list(HID.glob('0005:054C:0CE6.*'))
    if len(pads) != 1:
        raise SystemExit('Connect exactly one standard Bluetooth DualSense.')
    return pads[0], Path('/dev') / next((pads[0]/'hidraw').iterdir()).name


@contextlib.contextmanager
def hide(dev, raw):
    # chmod only held descriptors, so a replug cannot modify an unrelated node.
    nodes = [raw]
    for pattern in ('event*', 'js*', 'mouse*'):
        nodes.extend(Path('/dev/input')/p.name for p in dev.glob('input/input*/'+pattern))
    with contextlib.ExitStack() as stack:
        for path in nodes:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            s = os.fstat(fd)
            sysdev = Path(f'/sys/dev/char/{os.major(s.st_rdev)}:{os.minor(s.st_rdev)}').resolve()
            if not stat.S_ISCHR(s.st_mode) or s.st_uid or dev.resolve() not in sysdev.parents:
                raise RuntimeError(f'Unexpected device {path}')
            stack.callback(os.fchmod, fd, stat.S_IMODE(s.st_mode))
            os.fchmod(fd, 0o600)
        print('Restricted physical nodes:', *nodes, flush=True)
        yield


def steam_clients(proc=Path('/proc')):
    # Steam on the ARM64 snap runs via FEX, where /proc/PID/comm is "exe".
    for directory in proc.glob('[0-9]*'):
        try:
            argv0 = (directory/'cmdline').read_bytes().split(b'\0', 1)[0]
            if argv0.rsplit(b'/', 1)[-1] == b'steam' or (directory/'comm').read_bytes().strip() == b'steam':
                yield directory
        except OSError:
            continue


def steam_handles():
    clients = {p: 'Steam' for p in steam_clients()}
    for comm in Path('/proc').glob('[0-9]*/comm'):
        with contextlib.suppress(OSError):
            if comm.read_bytes().strip() == b'winedevice.exe':
                clients[comm.parent] = 'Wine/Proton'
    result = set()
    for client, label in clients.items():
        try:
            for fd in (client/'fd').iterdir():
                with contextlib.suppress(OSError):
                    name = os.readlink(fd)
                    if name.startswith(('/dev/input/', '/dev/hidraw')):
                        result.add((label, client.name, name))
        except OSError:
            continue
    return sorted(result)


def check_automatic(dev, raw, instance):
    # Only the Bluetooth hidraw device selected by the system rule may start us.
    if instance != raw.name or not instance.startswith("hidraw") or not instance[6:].isdigit():
        raise SystemExit("Bluetooth device changed during automatic startup.")
    if not (dev / 'hidraw' / instance).exists():
        raise SystemExit("Bluetooth device disappeared.")
    info = raw.stat(follow_symlinks=False)
    if not stat.S_ISCHR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o600:
        raise SystemExit("Bluetooth access rule is not active. Check 72-sparkpad.rules.")
    if any(HID.glob('0003:054C:0CE6.*')):
        raise SystemExit("A USB DualSense is already attached.")


def require_steam_closed():
    pids = [p.name for p in steam_clients()]
    if pids:
        raise SystemExit('Exit Steam completely first (detected PID ' + ', '.join(pids) +
                         '). Start Steam after SparkPad attaches USB.')


async def report_counts(pad):
    while True:
        await asyncio.sleep(10)
        print(f'[SparkPad] BT input={pad.inputs} USB output={pad.outputs} '
              f'nonzero rumble={pad.rumble_requests} triggers={pad.triggers} '
              f'PCM bytes={pad.audio_bytes} haptic frames={pad.frames} '
              f'USB input={pad.sent_inputs} BT gaps>20ms={pad.rx_gaps} '
              f'BT max gap={pad.rx_peak*1000:.1f}ms', flush=True)
        pad.rx_gaps = pad.rx_peak = 0


async def bridge(pad, fd):
    loop = asyncio.get_running_loop()
    lost = loop.create_future()

    def read():
        try:
            # Drain a bounded batch so stale analog positions are not replayed
            # across several USB requests. Yield often enough for audio I/O.
            for _ in range(32):
                b = os.read(fd, 1024)
                if not b:
                    raise IOError('Disconnected')
                report = usb_input(b)
                if report:
                    pad.publish(report)
        except BlockingIOError:
            pass
        except OSError as exc:
            loop.remove_reader(fd)
            lost.set_result(str(exc))

    ports = [int(row[1]) for line in (VHCI/'status').read_text().splitlines()
             if len(row := line.split()) >= 3 and row[0] == 'hs' and row[2] == '004']
    if not ports:
        raise SystemExit('No free VHCI high-speed port.')
    loop.add_reader(fd, read)
    try:
        kernel, local = socket.socketpair()
        with kernel, local:
            reader, writer = await asyncio.open_connection(sock=local)
            try:
                (VHCI/'attach').write_text(f'{ports[0]} {kernel.fileno()} 65537 3\n')
                kernel.close()
                print('Attached to VHCI port', ports[0], '— check with python3 sparkpad.py status', flush=True)
                print('SparkPad active. Traffic totals every 10 seconds.', flush=True)
                monitor = asyncio.create_task(report_counts(pad))
                service = asyncio.create_task(Device(pad, writer).serve(reader))
                try:
                    await asyncio.wait([lost, service], return_when=asyncio.FIRST_COMPLETED)
                    if lost.done():
                        print('Bluetooth disconnected:', lost.result())
                    else:
                        await service
                finally:
                    monitor.cancel()
                    service.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await service
            finally:
                writer.close()  # VHCI detaches on EOF
    finally:
        loop.remove_reader(fd)


def status():
    handles = steam_handles()
    for d in HID.glob('000[35]:054C:0CE6.*'):
        for label, pid, path in handles:
            node = Path(path)
            if (d/'hidraw'/node.name).exists() or any(d.glob('input/input*/'+node.name)):
                bus = 'Bluetooth' if d.name.startswith('0005') else 'USB'
                print(f'{label} PID {pid} holds {bus} {path}')
                if bus == 'Bluetooth' and not os.access(path, os.R_OK):
                    print('Steam retained Bluetooth access. Exit and reopen Steam with SparkPad running.')
        for p in d.glob('hidraw/*'):
            print('Bluetooth' if d.name.startswith('0005') else 'USB', p.name,
                  'accessible' if os.access('/dev/'+p.name, os.R_OK|os.W_OK) else 'restricted',
                  d.resolve())
    for card in Path('/proc/asound').glob('card*/stream0'):
        if 'dualsense' in card.read_text().lower():
            print(card, card.read_text().split('Capture:')[0])


def graph(kind):
    for obj in json.loads(subprocess.check_output(['pw-dump'])):
        if obj['type'].endswith(':'+kind):
            yield obj['id'], obj['info']['props'], obj['info'].get('params', {})


def supports_rumble(bitmap):
    # sysfs emits unpadded, most-significant-first unsigned long words.
    words = bitmap.split()
    return len(words) >= 2 and bool(int(words[-2], 16) & (1 << (0x50 - 64)))


def test_rumble():
    """Play an FF_RUMBLE effect through the virtual pad's evdev node (Linux arm64)."""
    nodes = [p for p in HID.glob('0003:054C:0CE6.*/input/input*/event*')
             if VHCI in p.resolve().parents and
             supports_rumble((p.parent/'capabilities/ff').read_text())]
    if len(nodes) != 1:
        raise SystemExit('Expected one virtual DualSense with FF_RUMBLE.')
    path = Path('/dev/input') / nodes[0].name
    print('Testing 800 ms of Linux force feedback on', path, flush=True)
    with path.open('r+b', buffering=0) as event:
        # struct ff_effect on 64-bit Linux. Closing the fd removes this effect.
        effect = bytearray(struct.pack('<Hh6xH4xHH28x', 0x50, -1, 800, 45000, 45000))
        fcntl.ioctl(event, 0x40304580, effect)
        idx = struct.unpack_from('<h', effect, 2)[0]
        event.write(struct.pack('@llHHi', 0, 0, 21, idx, 1))
        time.sleep(1)


def test_usb():
    """Exercise the virtual endpoints from the logged-in user's session."""
    status()
    pads = [d for d in HID.glob('0003:054C:0CE6.*') if VHCI in d.resolve().parents]
    if len(pads) != 1:
        raise SystemExit('Expected one virtual USB DualSense under VHCI.')
    if any(os.access('/dev/'+p.name, os.R_OK) for p in HID.glob('0005:054C:0CE6.*/hidraw/*')):
        raise SystemExit('Bluetooth hidraw still accessible. Run this check without sudo.')
    path = Path('/dev') / next((pads[0]/'hidraw').iterdir()).name
    with path.open('r+b', buffering=0) as usb:
        # Right trigger, continuous moderate resistance, then release.
        report = bytearray(48)
        report[0:2] = bytes([2, 4])
        report[11:14] = bytes([1, 60, 70])
        print('Gently squeeze R2 now. Resistance should last two seconds.', flush=True)
        try:
            usb.write(report)
            time.sleep(2)
        finally:
            report[11:14] = bytes([5, 0, 0])
            usb.write(report)
        usb.write(b'\x02' + bytes(47))
    cards = [(i, params) for i, props, params in graph('Device')
             if props.get('device.name', '').startswith('alsa_card.usb-')
             and 'dualsense' in props['device.name'].lower()]
    if len(cards) != 1:
        raise SystemExit('Expected a single DualSense PipeWire card. Check wpctl status.')
    card, params = cards[0]

    def sink():
        for _, props, _ in graph('Node'):
            if (str(props.get('device.id')) == str(card) and props.get('media.class') == 'Audio/Sink'
                    and str(props.get('audio.channels')) == '4'):
                return props

    target = sink()
    if not target:
        pro = next((p for p in params.get('EnumProfile', []) if p['name'] == 'pro-audio'), None)
        if pro:
            print('Selecting Pro Audio on the DualSense card.')
            subprocess.run(['wpctl', 'set-profile', str(card), str(pro['index'])], check=True)
            time.sleep(1)
            target = sink()
    if not target:
        raise SystemExit('No four-channel DualSense output. Check wpctl status.')
    positions = target.get('audio.position', 'FL,FR,RL,RR')
    if isinstance(positions, list):
        positions = ','.join(positions)
    positions = positions.strip('[] ').replace(' ', '')
    print('Sending separate left and right pulses via', target['node.name'])
    audio = bytearray()
    for n in range(48000):
        x = int(18500*math.sin(2*math.pi*85*n/48000))
        audio.extend(struct.pack('<4h', 0, 0, x if 4800<n<19200 else 0, x if 26400<n<40800 else 0))
    subprocess.run(['pw-cat', '-p', '--target', target['node.name'], '--rate', '48000',
                    '--channels', '4', '--channel-map', positions, '--format', 's16', '-'],
                   input=audio, check=True, timeout=8)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['probe', 'status', 'run', 'pulse', 'test-usb', 'test-rumble'])
    parser.add_argument('--automatic', metavar='HIDRAW', help='Device supplied by the systemd service')
    args = parser.parse_args()
    cmd = args.command
    if args.automatic is not None and cmd != 'run':
        parser.error('--automatic is only valid with run')
    if cmd == 'test-rumble':
        return test_rumble()
    if cmd == 'test-usb':
        return test_usb()
    if cmd == 'status':
        return status()
    dev, raw = locate()
    if cmd == 'run':
        if os.geteuid():
            raise SystemExit('Exit Steam, then use sudo python3 -I sparkpad.py run')
        if args.automatic is not None:
            check_automatic(dev, raw, args.automatic)
        else:
            require_steam_closed()
            subprocess.run(['/usr/sbin/modprobe', 'vhci_hcd'], check=True)
    with raw.open('r+b', buffering=0) as handle:
        fd = handle.fileno()
        pad = Pad(handle.write, features(fd))
        os.set_blocking(fd, False)
        import select
        start = time.monotonic()
        count = 0
        while time.monotonic()-start < .4 and select.select([fd], [], [], 1)[0]:
            b = usb_input(os.read(fd, 1024))
            if b:
                count += 1
                pad.input = b
        if not count:
            raise SystemExit('No valid Bluetooth input. Reconnect the controller.')
        print(raw, count, 'valid input reports. Calibration, pairing and firmware reads OK.')
        if cmd == 'pulse':
            for n in range(28):
                for i in range(512):
                    sample = int(4900*math.sin(2*math.pi*85*(n*512+i)/48000)) if n < 26 else 0
                    pad.pcm(struct.pack('<4h', 0, 0, sample, sample))
                time.sleep(.010)
            print(pad.frames, 'nonzero haptic frames written.')
        if cmd == 'run':
            pad.publish(pad.input)
            def stop(*args):
                raise KeyboardInterrupt
            for sig in (signal.SIGHUP, signal.SIGTERM):
                signal.signal(sig, stop)
            try:
                # The automatic rule protects input nodes even if they appear
                # after hidraw. Do not restore their permissions on service stop.
                managed = args.automatic is not None
                with contextlib.nullcontext() if managed else hide(dev, raw):
                    if not managed:
                        require_steam_closed()
                    asyncio.run(bridge(pad, fd))
            except KeyboardInterrupt:
                pass
            finally:
                if pad.triggers:
                    reset = bytearray(48)
                    reset[0:2] = bytes([2, 12])
                    reset[11] = reset[22] = 5
                    with contextlib.suppress(OSError):
                        pad.send(b'\x31\x00\x10'+reset[1:], 78)
                print('Trigger commands:', pad.triggers, 'Haptic frames:', pad.frames)


if __name__ == '__main__':
    main()
