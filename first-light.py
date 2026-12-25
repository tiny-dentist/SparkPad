"""Switch only 007 First Light's Steam Input override while Steam is closed."""
import argparse
import os
from pathlib import Path
from native.profile import MODES as modes, field, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['status', *modes])
    mode = parser.parse_args().mode
    if os.geteuid() == 0:
        raise SystemExit('Run without sudo.')
    root = Path.home()/'snap/steam/common/.local/share/Steam/userdata'
    files = list(root.glob('*/config/localconfig.vdf'))
    if len(files) != 1 or files[0].is_symlink():
        raise SystemExit('Expected one Steam account. Use game Properties → Controller instead.')
    path = files[0]
    original = path.read_bytes()
    try:
        offset, setting = field(original, b'UseSteamControllerConfig')
    except ValueError as err:
        raise SystemExit(str(err))
    current = next((name for name, value in modes.items() if value == setting), None)
    if current is None:
        raise SystemExit('Unrecognized Steam Input override.')
    print('007 First Light:', current)
    if mode in ('status', current):
        return
    new = original[:offset] + modes[mode] + original[offset+1:]
    save([(path, original, new)])
    print('Now using', mode, '— restore with python3 first-light.py', current)


if __name__ == '__main__':
    main()
