import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import sparkpad


class AutomaticStartup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hid = Path(tmp.name)
        self.dev = self.hid/'0005:054C:0CE6.0010'
        (self.dev/'hidraw').mkdir(parents=True)
        (self.dev/'hidraw/hidraw4').touch()
        mock = patch.object(sparkpad, 'HID', self.hid)
        mock.start()
        self.addCleanup(mock.stop)
        self.raw = MagicMock()
        self.raw.name = 'hidraw4'
        self.raw.stat.return_value = SimpleNamespace(st_mode=stat.S_IFCHR | 0o600, st_uid=0)

    def test_managed_device_while_steam_running(self):
        with patch.object(sparkpad,'steam_clients',return_value=[Path('/proc/1234')]):
            sparkpad.check_automatic(self.dev,self.raw,'hidraw4')
            with self.assertRaises(SystemExit):
                sparkpad.require_steam_closed()

    def test_duplicate_usb(self):
        (self.hid/'0003:054C:0CE6.0011').mkdir()
        with self.assertRaises(SystemExit):
            sparkpad.check_automatic(self.dev,self.raw,'hidraw4')

    def test_stale_instance(self):
        with self.assertRaises(SystemExit):
            sparkpad.check_automatic(self.dev,self.raw,'hidraw8')
        (self.dev/'hidraw/hidraw4').unlink()
        with self.assertRaises(SystemExit):
            sparkpad.check_automatic(self.dev,self.raw,'hidraw4')

    def test_missing_restriction(self):
        for mode, uid in [(stat.S_IFCHR|0o660,0),(stat.S_IFREG|0o600,0),(stat.S_IFCHR|0o600,1000)]:
            self.raw.stat.return_value = SimpleNamespace(st_mode=mode,st_uid=uid)
            with self.assertRaises(SystemExit):
                sparkpad.check_automatic(self.dev,self.raw,'hidraw4')
