import asyncio
import socket
import struct
import tempfile
import unittest
import zlib
from unittest.mock import patch
import sparkpad as s


class TestBridge(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.writes = []

        def write(b):
            self.writes.append(b)
            return len(b)

        self.pad = s.Pad(write, {5: b'\x05'+bytes(40)})

    def test_fex_steam(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = s.Path(tmp)
            for pid, name in [('100', 'steam'), ('101', 'steamwebhelper')]:
                directory = proc/pid
                directory.mkdir()
                (directory/'comm').write_bytes(b'exe\n')
                (directory/'cmdline').write_bytes(b'///home/user/steamrt64/'+name.encode()+b'\0-no-cef-sandbox\0')
            self.assertEqual(list(s.steam_clients(proc)), [proc/'100'])

    def test_traffic_counts(self):
        self.pad.output(b'\x02\x03\x00\x80\x40' + bytes(43))
        self.pad.output(b'\x02\x03' + bytes(46))
        self.pad.pcm(bytes(4096))
        self.assertEqual((self.pad.outputs, self.pad.rumble_requests, self.pad.audio_bytes), (2, 1, 4096))

    def test_ff_bitmap(self):
        self.assertTrue(s.supports_rumble('107030000 0'))
        self.assertFalse(s.supports_rumble('0'))

    def test_input(self):
        raw = b'\x31'+bytes(range(73))
        report = raw+struct.pack('<I', zlib.crc32(b'\xa1'+raw))
        self.assertEqual(s.usb_input(report), b'\x01'+bytes(range(1, 64)))
        self.assertIsNone(s.usb_input(report[:-1]+bytes([report[-1]^1])))

    def test_features(self):
        def ioctl(fd, cmd, buf):
            return len(buf)
        with patch.object(s.fcntl, 'ioctl', ioctl):
            self.assertEqual(s.features(1)[9][6], 2)
        self.assertIsNone(self.pad.control(bytes.fromhex('a101800303004000'), b''))
        self.assertEqual(self.pad.control(bytes.fromhex('a101050303002900'), b'')[0], 5)

    def test_outputs(self):
        report = bytes([2, 12])+bytes(range(46))
        for i in range(17):
            self.pad.output(report)
            b = self.writes[-1]
            self.assertEqual(len(b), 78)
            self.assertEqual(b[:50], bytes([49, (i%16)*16, 16])+report[1:])
            self.assertEqual(b[-4:], struct.pack('<I', zlib.crc32(b'\xa2'+b[:-4])))

    def test_audio(self):
        self.pad.pcm(struct.pack('<4h', 3000, 3000, 0, 0)*512)
        self.assertFalse(self.writes)
        self.pad.pcm(struct.pack('<4h', 0, 0, 32767, -32768)*512)
        self.pad.pcm(bytes(4096))
        self.assertEqual(len(self.writes), 3)
        self.assertEqual(self.writes[0][:50], bytes.fromhex('310010')+bytes(47))
        b = self.writes[1]
        self.assertEqual(len(b), 142)
        self.assertEqual(b[:13], bytes.fromhex('32109107fe00000000ff009240'))
        self.assertEqual(b[13:77], bytes([127, 128])*32)
        self.assertEqual(b[-4:], struct.pack('<I', zlib.crc32(b'\xa2'+b[:-4])))

    def test_rumble_to_pcm(self):
        pcm = struct.pack('<4h', 0, 0, 3200, 0)*512
        self.pad.pcm(pcm)
        self.pad.pcm(pcm)
        self.pad.output(bytes([2, 2]) + bytes(37) + bytes([4]) + bytes(8))
        self.pad.pcm(pcm)
        self.assertEqual([b[0] for b in self.writes], [49, 50, 50, 49, 49, 50])
        self.assertEqual(self.writes[-2][3:50], bytes(47))

    async def test_usbip(self):
        a, b = socket.socketpair()
        host, tx = await asyncio.open_connection(sock=a)
        reader, writer = await asyncio.open_connection(sock=b)
        service = asyncio.create_task(s.Device(self.pad, writer).serve(reader))

        async def submit(seq, ep, incoming, size, data=b'', setup=bytes(8), count=0):
            tx.write(struct.pack('!10I8s', 1, seq, 65537, incoming, ep, 0, size, 0, count, 0, setup)+data)
            ret = struct.unpack('!5Ii4I8x', await asyncio.wait_for(host.readexactly(48), 1))
            self.assertEqual((ret[0], ret[1], ret[5], ret[6], ret[8]), (3, seq, 0, size, count))
            return await host.readexactly((size if incoming else 0)+16*count)
        try:
            for key, length in ((256, 18), (512, 227), (0x2200, 289)):
                setup = struct.pack('<BBHHH', 129 if key==0x2200 else 128, 6, key, 3, length)
                self.assertEqual(await submit(key, 0, 1, length, setup=setup), s.DESC[key])
            self.pad.publish(bytes(range(64)))
            self.assertEqual(await submit(7, 4, 1, 64), self.pad.input)
            await submit(8, 3, 0, 48, b'\x02\x04'+bytes(46))
            self.assertEqual(self.pad.triggers, 1)
            pcm = struct.pack('<4h', 0, 0, 4096, -4096)*528
            iso = b''.join(struct.pack('!4I', i*384, 384, 0, 0) for i in range(11))
            result = await submit(9, 1, 0, len(pcm), pcm+iso, count=11)
            self.assertEqual(result[:16], struct.pack('!4I', 0, 384, 384, 0))
            self.assertEqual(self.writes[-1][13:77], bytes([16, 240])*32)
        finally:
            service.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await service
            tx.close()
            writer.close()
            await tx.wait_closed()
            await writer.wait_closed()
