"""Prepare and summarize a narrowly scoped Wine controller diagnostic."""
from pathlib import Path
import re

DEBUG = re.compile(rb'^\[Software\\\\Wine\\\\Debug\][^\n]*\n(?:#time=[^\n]*\n)?', re.M)
FILTER = b'"RelayInclude"="xinput9_1_0.XInputGetState;xinput1_4.XInputGetState"\n'


def filter_registry(data):
    found = list(DEBUG.finditer(data))
    if len(found) != 1 or b'"relayinclude"' in data.lower():
        raise ValueError('Unexpected Wine debug settings, skipping trace.')
    i = found[0].end()
    return data[:i] + FILTER + data[i:]


def configure(tmp):
    base = Path.home()/'snap/steam/common/sparkpad-test'
    path = tmp/'pfx/user.reg'
    if tmp.parent != base or not tmp.name.startswith('check-') or path.resolve() != path:
        raise ValueError('Expected a private diagnostic copy.')
    path.write_bytes(filter_registry(path.read_bytes()))


# XInput 9.1.0 can call 1.4 internally. Keep their calls separate.
CALL = re.compile(r'([0-9a-f]+:[0-9a-f]+):Call +(xinput\w+)\.XInputGetState\(([0-9a-f]+),',re.I)
RET = re.compile(r'([0-9a-f]+:[0-9a-f]+):Ret +(xinput\w+)\.XInputGetState\(\) retval=([0-9a-f]+)',re.I)


def results(lines):
    from collections import Counter, defaultdict
    pending = defaultdict(list)
    totals = Counter()
    for line in lines:
        if m := CALL.search(line):
            pending[m[1],m[2]].append(int(m[3],16))
        elif m := RET.search(line):
            calls = pending[m[1],m[2]]
            if calls:
                totals[m[2],calls.pop(),int(m[3],16)] += 1
    return totals


if __name__ == '__main__':
    import sys
    counts = results(sys.stdin)
    if not counts:
        raise SystemExit('No paired controller calls and results in this log.')
    for (dll, slot, code), n in sorted(counts.items()):
        label = {0:'success',160:'bad arguments (160)',1167:'disconnected (1167)'}.get(code,code)
        print(dll, 'slot', -1 if slot == 0xffffffff else slot, 'result', label, 'count',n)
