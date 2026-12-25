"""Count XInput requests from the game process only. Do not print trace contents."""
import argparse
from collections import Counter
from datetime import datetime
import os
from pathlib import Path
import re

TRACE = Path.home()/'snap/steam/common/sparkpad-test/first-light-trace/steam-3768760.log'
LINE = re.compile(r'^\d+(?:\.\d+)?:([0-9a-f]+):[0-9a-f]+:trace:(.*)', re.I)
REQUEST = re.compile(r'xinput:XInput(GetState|SetState) index (-?\d+),')
DEVICE = re.compile(r'xinput:open_device_at_index .*VID_054C&PID_0CE6.* at index (\d+),',re.I)


def summarize(lines):
    games, slots, reads, writes = set(), set(), Counter(), Counter()
    for line in lines:
        m = LINE.match(line)
        if not m:
            continue
        pid, body = m.groups()
        if body.startswith('loaddll:build_module Loaded ') and '\\007firstlight.exe"' in body.lower():
            games.add(pid)
        if pid not in games:
            continue
        if dev := DEVICE.match(body):
            slots.add(int(dev[1]))
        if call := REQUEST.match(body):
            slot = int(call[2])
            if slot == 0xffffffff:
                slot = -1
            (reads if call[1]=='GetState' else writes)[slot] += 1
    return len(games), sorted(slots), dict(reads), dict(writes)


def arm(path=TRACE):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Unexpected trace path.')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = path.parent/'next'
    if marker.exists():
        raise ValueError('Already armed.')
    if path.exists():
        stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y%m%d-%H%M%S')
        # Keep the original trace readable until the next launch replaces it.
        saved = path.with_name(path.stem+'-'+stamp+'.log')
        if not saved.exists():
            os.link(path, saved)
        elif not saved.samefile(path):
            raise ValueError('An unrelated archive already exists.')
    marker.touch(exist_ok=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', action='store_true',help='Preserve old log and trace the next game launch.')
    args = parser.parse_args()
    if os.geteuid()==0:
        raise SystemExit('Run as the desktop user.')
    if args.arm:
        from client import require_idle
        require_idle()
        arm()
        print('Next launch armed. No game started.')
    if not TRACE.is_file():
        print('No existing trace.')
        return
    print('Trace last modified', datetime.fromtimestamp(TRACE.stat().st_mtime).isoformat(timespec='seconds'))
    with TRACE.open(errors='replace') as f:
        n,slots,reads,writes = summarize(f)
    print('Game processes',n,'DualSense slots opened',slots)
    print('XInput reads by slot',reads,'vibration requests by slot',writes)


if __name__ == '__main__':
    main()
