"""Filter legacy Wine XInput records for the DualSense only."""
import re

PREFIX = rb'[System\\ControlSet001\\Enum\\WINEXINPUT\\VID_054C&PID_0CE6&IG_'
def filtered(data):
    if not data.startswith(b'WINE REGISTRY Version 2\n'):
        raise ValueError('Unexpected system registry format')
    chunks = re.split(rb'(?m)(?=^\[)',data)
    keep = []
    for chunk in chunks:
        if chunk.startswith(PREFIX) and re.match(rb'(00|03)\\\\',chunk[len(PREFIX):]):
            continue
        keep.append(chunk)
    return b''.join(keep)


def apply():
    import os
    from pathlib import Path
    from tempfile import mkstemp
    from diagnose import write, require_idle, REG, CONF, USER_CONFIG
    if os.geteuid()==0 or CONF.read_text()!=USER_CONFIG:
        raise SystemExit('Expected the desktop user and the verified 007 native profile.')
    require_idle()
    path=REG.with_name('system.reg')
    if path.resolve()!=path or path.stat().st_uid!=os.getuid():
        raise SystemExit('Unexpected prefix path or owner')
    original=path.read_bytes()
    updated=filtered(original)
    if updated==original:
        print('No matching legacy entries.')
        return
    if original.count(PREFIX)!=20 or updated.count(PREFIX) or original.count(b'"HardwareId"')-updated.count(b'"HardwareId"')!=4 or original.count(b"&MI_03")!=updated.count(b"&MI_03"):
        raise SystemExit('Registry differs from the tested copy.')
    base=Path.home()/'snap/steam/common/sparkpad-test/registry-backups'
    base.mkdir(mode=0o700,parents=True,exist_ok=True)
    if base.resolve()!=base:
        raise SystemExit('Unexpected backup path.')
    fd,backup=mkstemp(prefix='3768760-before-pnp-',suffix='.reg',dir=base)
    with os.fdopen(fd,'wb') as handle:
        handle.write(original)
        handle.flush()
        os.fsync(handle.fileno())
    if Path(backup).read_bytes()!=original:
        raise SystemExit('Backup verification failed')
    print('Verified backup',backup,flush=True)
    write(path,original,updated)
    if path.read_bytes()!=updated:
        raise SystemExit('Registry changed after update. Check before proceeding.')
    print('Removed the four old DualSense XInput records and their child keys.')


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', required=True)
    parser.parse_args()
    apply()
