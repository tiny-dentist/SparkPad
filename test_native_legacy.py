import unittest
from native.legacy import PREFIX, filtered


class LegacyTest(unittest.TestCase):
    def test_scope(self):
        header=b'WINE REGISTRY Version 2\n\n'
        record=PREFIX+rb'00\\example] 1794667444'+b'\n"HardwareId"="value"\n\n'
        other=b''.join(record.replace(a,b) for a,b in (
            (b'IG_',b'MI_'),(b'IG_',b'XI_'),(b'WINEXINPUT',b'HID'),
            (b'054C',b'045E'),(b'0CE6',b'0DF2'),(b'IG_00',b'IG_04')))
        result=filtered(header+record+other+record.replace(b'IG_00',b'IG_03'))
        self.assertEqual(result,header+other)
        self.assertEqual(filtered(result),result)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            filtered(b'unknown registry')
