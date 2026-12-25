import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from native import client, slots


class SlotTests(unittest.TestCase):
    def test_filter_out_other_processes(self):
        lines = [
            r'4.000:001c:0008:trace:loaddll:build_module Loaded L"S:\007FirstLight.exe" at 0',
            '4.002:001c:0020:trace:xinput:open_device_at_index opened device VID_054C&PID_0CE6 at index 0, automatic Sony fallback 1',
            '4.003:0008:0004:trace:xinput:XInputGetState index 3, state',
            '4.004:001c:0008:trace:xinput:XInputGetState index 4294967295, state',
            '4.005:001c:0008:trace:xinput:XInputSetState index -1, vibration',
            '4.006:001c:0008:trace:xinput:XInputGetState index 0, state',
        ]
        self.assertEqual(slots.summarize(lines), (1,[0],{-1:1,0:1},{-1:1}))

    def test_trace_rotation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'trace.log'
            path.write_text('before')
            slots.arm(path)
            with self.assertRaises(ValueError):
                slots.arm(path)
            (path.parent/'next').unlink()
            path.unlink()  # Proton recreates this file
            path.write_text('after')
            self.assertEqual(next(path.parent.glob('trace-*.log')).read_text(),'before')

    def test_paired_client_switch(self):
        with TemporaryDirectory() as tmp, patch.object(client, 'require_idle'):
            root = Path(tmp)
            tool = root/'compatibilitytools.d'/client.NAME
            tool.mkdir(parents=True)
            (tool/'compatibilitytool.vdf').write_text(client.MANIFEST)
            hashes = {}
            for rel in client.FILES:
                versions = []
                for base in [tool,root/client.GE]:
                    dest = base/'files/lib/wine'/rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(str(dest))
                    versions.append(client.digest(dest))
                hashes[rel] = tuple(versions)
            with patch.object(client, 'FILES', hashes):
                self.assertEqual(client.switch(root,'status'),0)
                self.assertEqual(client.switch(root,'apply'),1)
                self.assertEqual(client.switch(root,'status'),1)
                self.assertEqual(client.switch(root,'restore'),0)
                (tool/'files/lib/wine'/next(iter(hashes))).write_text('changed')
                with self.assertRaises(ValueError):
                    client.switch(root,'apply')


class ResultTests(unittest.TestCase):
    def test_filter_requires_unambiguous_debug_section(self):
        from native.returns import filter_registry, FILTER
        raw = b'[Software\\\\Wine\\\\Debug] 123\n#time=123\n"RelayExclude"="foo"\n'
        self.assertEqual(filter_registry(raw).replace(FILTER,b''),raw)
        for invalid in (b'',raw*2,raw+FILTER):
            with self.assertRaises(ValueError):
                filter_registry(invalid)

    def test_nested_calls_and_parallel_threads(self):
        from native.returns import results
        lines = ['0001:0002:Call xinput9_1_0.XInputGetState(00000000,1234)',
                 '0001:0002:Call xinput1_4.XInputGetState(00000000,1234)',
                 '0001:0003:Call xinput1_4.XInputGetState(00000001,5678)',
                 '0001:0002:Ret  xinput1_4.XInputGetState() retval=00000000',
                 '0001:0003:Ret  xinput1_4.XInputGetState() retval=0000048f',
                 '0001:0002:Ret  xinput9_1_0.XInputGetState() retval=00000000']
        self.assertEqual(results(lines), {('xinput1_4',0,0):1,('xinput1_4',1,1167):1,
                                          ('xinput9_1_0',0,0):1})

    def test_invalid_slot_forwarded_once_at_each_layer(self):
        from native.returns import results
        lines = [
            '2661.874:013c:0140:Call xinput9_1_0.XInputGetState(ffffffff,005fd6a0)',
            '2661.874:013c:0140:Call xinput1_4.XInputGetState(ffffffff,005fd6a0)',
            '2661.874:013c:0140:Ret  xinput1_4.XInputGetState() retval=000000a0',
            '2661.874:013c:0140:Ret  xinput9_1_0.XInputGetState() retval=000000a0',
        ]
        self.assertEqual(results(lines), {('xinput9_1_0',0xffffffff,160):1,('xinput1_4',0xffffffff,160):1})
