import unittest
from native.profile import FLAGS, plan

SETTINGS = b'''\t"3768760"
\t{
\t\t"cloud"
\t\t{
\t\t\t"LaunchOptions" "ignore"
\t\t}
\t\t"LaunchOptions"  "MANGOHUD_CONFIG=fps mangohud %command%"
\t}
\t"other"
\t{
\t\t"LaunchOptions"  "%command%"
\t\t"UseSteamControllerConfig" "2"
\t}
\t"3768760"
\t{
\t\t"UseSteamControllerConfig" "2"
\t}
'''


class TestProfile(unittest.TestCase):
    def test_scoped_change_and_rollback(self):
        for data in [SETTINGS, SETTINGS.replace(b'\n', b'\r\n')]:
            result = plan(data)
            self.assertEqual(result.count(FLAGS), 1)
            self.assertIn(FLAGS+b'MANGOHUD_CONFIG=fps mangohud %command%', result)
            self.assertIn(b'"LaunchOptions" "ignore"', result)
            self.assertEqual(result.count(b'"UseSteamControllerConfig" "2"'), 1)
            self.assertEqual(plan(result, restore=True), data)
            with self.assertRaises(ValueError):
                plan(result)

    def test_stock_native_after_manual_or_legacy_setting(self):
        from native.profile import field
        applied = plan(SETTINGS)
        offset, setting = field(applied, b'UseSteamControllerConfig')
        self.assertEqual(setting, b'0')
        for mode in (b'0', b'1'):
            current = applied[:offset] + mode + applied[offset+1:]
            stock = plan(current, restore=True, keep_native=True)
            self.assertEqual(field(stock, b'UseSteamControllerConfig')[1], b'0')
            self.assertEqual(field(stock, b'LaunchOptions'), field(SETTINGS, b'LaunchOptions'))
            self.assertEqual(plan(current, restore=True), SETTINGS)
        with self.assertRaises(ValueError):
            plan(applied[:offset]+b'2'+applied[offset+1:], restore=True, keep_native=True)

    def test_conflicting_or_missing_fields(self):
        for data in (SETTINGS*2, SETTINGS.replace(b'MANGOHUD_CONFIG', b'PROTON_SONY_AUTO_XINPUT'),
                     SETTINGS.replace(b'%command%', b''), SETTINGS.replace(b'3768760', b'12345')):
            with self.assertRaises(ValueError):
                plan(data)
        with self.assertRaises(ValueError):
            plan(SETTINGS, restore=True)


class TestMapping(unittest.TestCase):
    @staticmethod
    def config(other=False):
        body = b'\t'*4 + b'"AnotherSetting"\t\t"1"\n'
        if other:
            body += (b'\t'*4+b'"CompatToolMapping"\n'+b'\t'*4+b'{\n'+
                     b'\t'*5+b'"0"\n'+b'\t'*5+b'{\n'+
                     b'\t'*6+b'"name"\t\t"proton_experimental"\n'+
                     b'\t'*5+b'}\n'+b'\t'*4+b'}\n')
        for i, name in reversed(list(enumerate([b'InstallConfigStore', b'Software', b'Valve', b'Steam']))):
            pad = b'\t'*i
            body = pad+b'"'+name+b'"\n'+pad+b'{\n'+body+pad+b'}\n'
        return body

    def test_mapping_round_trip(self):
        from native.profile import mapping, TOOL
        for other in [False, True]:
            for nl in [b'\n', b'\r\n']:
                config = self.config(other).replace(b'\n', nl)
                new = mapping(config)
                self.assertEqual(new.count(TOOL.encode()), 1)
                self.assertEqual(new.count(b'proton_experimental'), int(other))
                self.assertEqual(mapping(new, True), config)
                with self.assertRaises(ValueError):
                    mapping(new)
                with self.assertRaises(ValueError):
                    mapping(new.replace(TOOL.encode(), b'other'), True)
                with self.assertRaises(ValueError):
                    mapping(config, True)

    def test_missing_or_duplicate_steam(self):
        from native.profile import mapping
        for data in [self.config()*2, self.config().replace(b'"Steam"', b'"Other"')]:
            with self.assertRaises(ValueError):
                mapping(data)

    def test_concurrent_change_rolls_back_first_write(self):
        from native.profile import save
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        with TemporaryDirectory() as folder, patch('native.profile.require_steam_closed'):
            one, two = Path(folder)/'one', Path(folder)/'two'
            one.write_bytes(b'old')
            two.write_bytes(b'changed')
            with self.assertRaises(SystemExit):
                save([(one,b'old',b'new'),(two,b'old',b'new')])
            self.assertEqual(one.read_bytes(),b'old')
            self.assertEqual(two.read_bytes(),b'changed')

    def test_custom_tool_round_trip(self):
        from native.profile import mapping
        from native.mixed import NAME
        for other in [True, False]:
            config = self.config(other)
            new = mapping(config, tool=NAME)
            self.assertIn(NAME.encode(), new)
            self.assertEqual(mapping(new, restore=True, tool=NAME), config)
            with self.assertRaises(ValueError):
                mapping(new, restore=True)

    def test_local_tool_keeps_stock_graphics(self):
        from native import mixed
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for base, version in [(mixed.STOCK, 'experimental-11.0-20261209-x86_64'), (mixed.GE, 'GE-Proton11-12')]:
                path = root/base
                path.mkdir(parents=True)
                (path/'version').write_text(version)
                (path/'proton').write_text(version)
                for arch, names in mixed.PARTS.items():
                    dest = path/'files/lib/wine'/arch
                    dest.mkdir(parents=True)
                    for name in (*names, 'd3d12.dll', 'dxgi.dll'):
                        (dest/name).write_text(version)
                        (dest/name).chmod(0o444)
            installed = mixed.install(root)
            for name, donor in [('winebus.sys', mixed.GE), ('hidclass.sys', mixed.GE),
                                ('dxgi.dll', mixed.STOCK), ('d3d12.dll', mixed.STOCK)]:
                part = Path('files/lib/wine/x86_64-windows')/name
                self.assertEqual((installed/part).read_text(), (root/donor/'version').read_text())
                self.assertEqual((root/mixed.STOCK/part).read_text(), (root/mixed.STOCK/'version').read_text())
            with self.assertRaises(ValueError):
                mixed.install(root)


class TestTrace(unittest.TestCase):
    def test_trace_once_for_007_only(self):
        import os
        import sys
        from native.mixed import USER_CONFIG, SETTINGS
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            steam = Path(folder)/'.local/share/Steam'
            marker = Path(folder)/'sparkpad-test/first-light-trace/next'
            marker.parent.mkdir(parents=True)
            marker.touch()
            def launch(app, verb):
                scope = {}
                with patch.dict(os.environ, SteamGameId=app, STEAM_COMPAT_CLIENT_INSTALL_PATH=str(steam)), patch.object(sys,'argv',['proton',verb]):
                    exec(USER_CONFIG, scope)
                return scope['user_settings']
            self.assertEqual(launch('0','run'), SETTINGS)
            self.assertEqual(launch('3768760','runinprefix'), SETTINGS)
            self.assertTrue(marker.exists())
            config = launch('3768760','waitforexitandrun')
            self.assertEqual(config['PROTON_LOG_DIR'],str(marker.parent))
            self.assertIn('+xinput', config['WINEDEBUG'])
            self.assertFalse(marker.exists())
            self.assertEqual(config['PROTON_SONY_AUTO_XINPUT'], '0')
            self.assertEqual(launch('3768760','waitforexitandrun'), dict(SETTINGS, PROTON_SONY_AUTO_XINPUT='0'))
