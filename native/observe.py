"""Read-only SparkPad USB and PipeWire link observer. Never grabs the device."""
import argparse
import json
import os
from pathlib import Path
import select
import subprocess
import time


def routes(objects):
    props = {o['id']: o.get('info', {}).get('props', {}) for o in objects}
    sinks = {n for n, p in props.items() if p.get('media.class') == 'Audio/Sink'
             and 'usb-Sony_Interactive_Entertainment_DualSense' in p.get('node.name', '')}
    result = set()
    for obj in objects:
        info = obj.get('info', {})
        if info.get('state') != 'active' or info.get('input-node-id') not in sinks:
            continue
        port = props.get(info.get('input-port-id'), {})
        source = props.get(info.get('output-node-id'), {})
        result.add((source.get('application.process.binary') or source.get('application.name') or '?',
                    port.get('audio.channel', '?')))
    return sorted(result)


def sample(fd, seconds):
    end = time.monotonic() + seconds
    count = cross = stick = pull = 0
    feedback = set()
    while time.monotonic() < end:
        if not select.select([fd], [], [], max(0, end-time.monotonic()))[0]:
            break
        report = os.read(fd, 128)
        if not report:
            raise SystemExit('USB disconnected')
        if len(report) != 64 or report[0] != 1:
            continue
        count += 1
        cross += bool(report[8] & 0x20)
        stick += max(abs(x-128) for x in report[1:3]) > 55
        pull = max(pull, report[6])
        # USB includes the report ID. DualSense Explorer offsets are payload-relative.
        feedback.add(report[42:44].hex())
    return dict(reports=count, cross=cross, stick=stick, R2_max=pull,
                R2_L2_feedback=sorted(feedback))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=30)
    args = parser.parse_args()
    devices = list(Path('/sys/devices/platform').glob('vhci_hcd.*/usb*/*/*/0003:054C:0CE6.*/hidraw/hidraw*'))
    if len(devices) != 1:
        raise SystemExit('Expected one SparkPad USB device')
    with open('/dev/'+devices[0].name, 'rb', buffering=0) as device:
        end = time.monotonic()+args.seconds
        while time.monotonic() < end:
            data = sample(device.fileno(), min(2, end-time.monotonic()))
            try:
                snapshot, _ = json.JSONDecoder().raw_decode(subprocess.check_output(['pw-dump'], timeout=3, text=True).lstrip())
                data['active_sink_links'] = routes(snapshot)
            except (ValueError, subprocess.SubprocessError):
                data['active_sink_links'] = None
            print(time.strftime('%T'), json.dumps(data), flush=True)


if __name__ == '__main__':
    main()
