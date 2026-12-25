"""Prepare the scoped First Light settings. Does not launch Steam or a game."""
import argparse
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sparkpad import require_steam_closed
from native import mixed

MODES = {'native': b'0', 'default': b'1', 'steam-input': b'2'}
TOOL = 'GE-Proton11-12-x86_64'
FLAGS = (b'PROTON_KEEP_SONY_AUDIO_ENDPOINT_VISIBLE=1 '
         b'PROTON_SONY_WINDOWS_DEVICE_NAMES=1 ')
APP = re.compile(rb'^(?P<indent>[ \t]*)"3768760"[ \t]*\r?\n(?P=indent)\{[ \t]*\r?\n'
                 rb'(?P<body>.*?)^(?P=indent)\}[ \t]*\r?$', re.M | re.S)


def field(data, name):
    """Match a direct child of this AppID, never another game or a nested key."""
    matches = []
    for section in APP.finditer(data):
        prefix = re.escape(section['indent'] + b'\t')
        rx = rb'^' + prefix + b'"' + name + rb'"[ \t]+"((?:[^"\\\r\n]|\\.)*)"[ \t]*\r?$'
        for m in re.finditer(rx, section['body'], re.M):
            matches.append((section.start('body')+m.start(1), m[1]))
    if len(matches) != 1:
        raise ValueError('Expected one existing ' + name.decode() + ' for 007 First Light.')
    return matches[0]


def plan(data, restore=False, *, keep_native=False):
    i, setting = field(data, b'UseSteamControllerConfig')
    j, options = field(data, b'LaunchOptions')
    if restore:
        if setting not in (MODES['native'], MODES['default']) or not options.startswith(FLAGS):
            raise ValueError('Expected the staged GE settings. Refusing to overwrite other edits.')
        new_setting = MODES['native' if keep_native else 'steam-input']
        new_options = options[len(FLAGS):]
    else:
        if setting != b'2':
            raise ValueError('Expected the verified Steam Input fallback before applying.')
        if options.count(b'%command%') != 1 or any(x in options for x in (
                b'PROTON_SONY_', b'PROTON_KEEP_SONY_', b'PROTON_DISABLE_HIDRAW')):
            raise ValueError('Unexpected or conflicting launch options. Nothing changed.')
        new_setting, new_options = MODES['native'], FLAGS + options
    out = data[:i] + new_setting + data[i+1:]
    return out[:j] + new_options + out[j+len(options):]


def child(data, region, depth, key, optional=False):
    """Locate one tab-indented VDF group at the requested nesting level."""
    tabs = b'\t' * depth
    match = list(re.compile(rb'^' + tabs + b'"' + key + rb'"[ \t]*\r?$', re.M | re.I)
                 .finditer(data, *region))
    if not match and optional:
        return None
    if len(match) != 1:
        raise ValueError('Unexpected Steam config section: ' + key.decode())
    start = match[0].start()
    group = re.compile(tabs + b'"' + key + rb'"[ \t]*\r?\n' + tabs +
                       rb'\{[ \t]*\r?\n(?P<body>.*?)^' + tabs + rb'\}[ \t]*\r?\n',
                       re.S | re.M | re.I).match(data, start, region[1])
    if not group:
        raise ValueError('Malformed Steam config section: ' + key.decode())
    return group


def mapping(data, restore=False, *, tool=TOOL):
    """Set a per-title override. Never change the global Proton fallback."""
    bounds = (0, len(data))
    for depth, name in enumerate((b'InstallConfigStore', b'Software', b'Valve', b'Steam')):
        bounds = child(data, bounds, depth, name).span('body')
    tools = child(data, bounds, 4, b'CompatToolMapping', optional=True)
    if data.lower().count(b'"compattoolmapping"') != int(tools is not None):
        raise ValueError('Unexpected CompatToolMapping structure.')
    nl = b'\r\n' if b'\r\n' in data else b'\n'

    def line(depth, value):
        return b'\t' * depth + value + nl

    fields = {b'name': tool.encode(), b'config': b'', b'priority': b'250'}
    entry = (line(5, b'"3768760"') + line(5, b'{') +
             b''.join(line(6, b'"' + key + b'"\t\t"' + val + b'"')
                      for key, val in fields.items()) + line(5, b'}'))
    if tools is None:
        if restore:
            raise ValueError('No Proton mapping to remove.')
        pos = bounds[1]
        group = line(4, b'"CompatToolMapping"') + line(4, b'{') + entry + line(4, b'}')
        return data[:pos] + group + data[pos:]
    if not restore:
        if b'"3768760"' in tools['body'] or not tools['body'].strip():
            raise ValueError('Existing 007 tool selection or empty mapping. No changes made.')
        pos = tools.end('body')
        return data[:pos] + entry + data[pos:]
    game = child(data, tools.span('body'), 5, b'3768760')
    lines = game['body'].splitlines()
    expected = {b'"' + key + b'" "' + val + b'"' for key, val in fields.items()}
    if len(lines) != len(expected) or {b' '.join(row.split()) for row in lines} != expected:
        raise ValueError('The 007 tool selection has changed. Refusing to overwrite it.')
    if tools['body'].strip() == game[0].strip():
        return data[:tools.start()] + data[tools.end():]
    return data[:game.start()] + data[game.end():]


def write_one(path, original, new):
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(new)
            f.flush()
            os.fchmod(f.fileno(), path.stat().st_mode & 0o777)
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        require_steam_closed()
        if path.is_symlink() or path.read_bytes() != original:
            raise SystemExit('Steam configuration changed concurrently. Aborting.')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save(changes):
    require_steam_closed()
    written = []
    try:
        for path, before, after in changes:
            write_one(path, before, after)
            written.append((path, before, after))
        for path, _, after in changes:
            if path.read_bytes() != after:
                raise SystemExit('Could not verify ' + path.name)
    except BaseException:
        for path, before, after in reversed(written):
            write_one(path, after, before)
        raise


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('action', choices=['preview', 'apply', 'restore', 'stock', 'status', 'mixed', 'unmix', 'preview-mixed'], nargs='?', default='preview')
    action = args.parse_args().action
    if os.geteuid() == 0:
        raise SystemExit('Use the desktop account without sudo.')
    root = Path.home()/'snap/steam/common/.local/share/Steam'
    paths = list((root/'userdata').glob('*/config/localconfig.vdf'))
    if len(paths) != 1 or paths[0].is_symlink():
        raise SystemExit('Unable to identify one Steam account.')
    if action in ('preview', 'apply') and not (root/'compatibilitytools.d'/TOOL/'proton').is_file():
        raise SystemExit('Missing ' + TOOL)
    config = root/'config/config.vdf'
    if config.is_symlink() or not config.is_file():
        raise SystemExit('Expected a regular Steam config.vdf.')
    changes = []
    try:
        if action == 'status':
            data = paths[0].read_bytes()
            mode = field(data, b'UseSteamControllerConfig')[1]
            name = next((k for k, v in MODES.items() if mode == v), 'unknown')
            flags = field(data, b'LaunchOptions')[1].startswith(FLAGS)
            cfg = config.read_bytes()
            try:
                mapping(cfg, restore=True)
                selection = TOOL
            except ValueError:
                try:
                    mapping(cfg, restore=True, tool=mixed.NAME)
                    selection = mixed.NAME
                except ValueError:
                    mapping(cfg)  # Validate that no per-game override exists
                    selection = 'inherited Proton selection'
            print('007 First Light:', selection, '| controller:', name, '| Sony flags in launch options:', flags)
            if selection == mixed.NAME:
                settings = root/'compatibilitytools.d'/mixed.NAME/'user_settings.py'
                if not settings.is_file() or settings.read_text() != mixed.USER_CONFIG:
                    raise ValueError('Custom tool settings missing or changed.')
                print('Custom tool settings verified. Sony audio enabled. Automatic XInput fallback disabled for 007.')
            return
        if action in ('mixed', 'unmix', 'preview-mixed'):
            cfg = config.read_bytes()
            new = mapping(cfg, restore=action=='unmix', tool=mixed.NAME)
            if action != 'unmix':
                account = paths[0].read_bytes()
                if field(account, b'UseSteamControllerConfig')[1] != MODES['native']:
                    raise ValueError('Expected Steam Input disabled for 007.')
                if b'PROTON_SONY_' in field(account, b'LaunchOptions')[1]:
                    raise ValueError('Unexpected Sony launch flags.')
                if mapping(new, restore=True, tool=mixed.NAME) != cfg:
                    raise ValueError('Mixed profile rollback check failed.')
                if action == 'preview-mixed':
                    print('Verified 007 native input and reversible tool selection. No changes made.')
                    return
                require_steam_closed()
                target = root/'compatibilitytools.d'/mixed.NAME
                if not target.exists():
                    mixed.install(root)
                if (target.is_symlink() or not (target/'proton').is_file()
                        or (target/'compatibilitytool.vdf').read_text() != mixed.MANIFEST
                        or (target/'user_settings.py').read_text() != mixed.USER_CONFIG):
                    raise ValueError('Unexpected contents of the custom tool.')
                if paths[0].read_bytes() != account:
                    raise ValueError('Steam account settings changed, aborting.')
            save([(config, cfg, new)])
            print('007 tool:', mixed.NAME if action == 'mixed' else 'Steam default')
            return
        for path, edit in [(paths[0], plan), (config, mapping)]:
            original = path.read_bytes()
            restore = action in ('restore', 'stock')
            if action == 'stock' and edit is plan:
                new = plan(original, restore=True, keep_native=True)
            else:
                new = edit(original, restore=restore)
            if not restore and edit(new, restore=True) != original:
                raise ValueError('Rollback check failed for ' + path.name)
            changes.append((path, original, new))
    except ValueError as err:
        raise SystemExit(str(err))
    if action == 'preview':
        print('No changes made. Rollback reproduces both files byte for byte.')
        print('Only for 007 First Light: select', TOOL, 'disable Steam Input and prepend', FLAGS.decode())
        print('Existing launch options and global Proton selection preserved.')
        return
    save(changes)
    if action == 'stock':
        print('Removed GE override and flags. Steam Input disabled, inherited Proton selection.')
    elif action == 'apply':
        print('Selected', TOOL, 'with both Sony settings and native input for 007 First Light.')
        print('To undo after exiting Steam: python3 native/profile.py restore')
    else:
        print('Restored Steam Input, the previous launch options and inherited Proton selection.')


if __name__ == '__main__':
    main()
