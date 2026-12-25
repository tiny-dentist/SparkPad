#!/bin/bash
# Run a short vibration using the Steam Snap's SDL3 under FEX. No sudo.
set -eu
if (( EUID == 0 )); then echo "Run as your desktop user."; exit 1; fi
if (( $# > 1 )) || [[ ${1:-} != "" && $1 != --both ]]; then
    echo "Usage: $0 [--both]" >&2
    exit 2
fi
shopt -s nullglob
devices=(/sys/devices/platform/vhci_hcd.*/usb*/[0-9]*-*/[0-9]*-*:1.3/0003:054C:0CE6.*/input/input*/event*)
event=
for node in "${devices[@]}"; do
    if [[ $(cat "$node/../capabilities/ff") != 0 ]]; then
        if [[ -n $event ]]; then echo "Multiple virtual pads"; exit 1; fi
        event=/dev/input/${node##*/}
        hidnodes=( "${node%/input/*}"/hidraw/hidraw* )
        (( ${#hidnodes[@]} == 1 )) || { echo "Expected one USB HID node"; exit 1; }
        raw=/dev/${hidnodes[0]##*/}
    fi
done
[[ -n $event ]] || { echo 'No virtual USB DualSense with force feedback.'; exit 1; }
echo "Testing $event through the Steam Snap"
snap run --shell steam -c '
export FEX_SERVERSOCKETPATH=$SNAP_USER_COMMON/.fex-emu/FEXServer.Socket
export FEX_APP_CONFIG_LOCATION=$SNAP_USER_COMMON/fex_config/
export FEX_ROOTFS=$SNAP_USER_COMMON/x86_rootfs/
exec "$SNAP/usr/bin/FEX" /usr/bin/python3 -u - "$1" "$2" "$3"
' sparkpad "$event" "${1:-single}" "$raw" <<'PY'
import ctypes as c
import os
import sys
import time

s = c.CDLL(os.environ['SNAP_USER_COMMON'] + '/.local/share/Steam/steamrt64/libSDL3.so.0')
P = c.c_void_p

def fn(name, out, *args):
    f = getattr(s, 'SDL_' + name)
    f.restype = out
    f.argtypes = args
    return f

err = fn('GetError', c.c_char_p)
if not fn('Init', c.c_bool, c.c_uint)(0x2000):
    raise SystemExit(err())
try:
    n = c.c_int()
    ids = fn('GetJoysticks', c.POINTER(c.c_uint), P)(c.byref(n))
    for i in range(n.value):
        path = fn('GetJoystickPathForID', c.c_char_p, c.c_uint)(ids[i])
        if path not in (os.fsencode(sys.argv[1]), os.fsencode(sys.argv[3])):
            continue
        print("SDL selected", os.fsdecode(path))
        joystick = fn('OpenJoystick', P, c.c_uint)(ids[i])
        if not joystick:
            raise SystemExit(err())
        rumble = fn('RumbleJoystick', c.c_bool, P, c.c_ushort, c.c_ushort, c.c_uint)
        print('1. Steam SDL3 — short pulse (0.7 seconds)')
        if not rumble(joystick, 44000, 44000, 700):
            raise SystemExit(err())
        print('Steam SDL3 accepted 700 ms rumble.')
        for _ in range(100):
            s.SDL_UpdateJoysticks()
            time.sleep(.01)
        break
    else:
        raise SystemExit('SDL did not enumerate the virtual USB controller.')
finally:
    s.SDL_Quit()

if sys.argv[2] == '--both':
    import fcntl
    import struct
    print('Waiting three seconds before the Linux test...')
    time.sleep(3)
    with open(sys.argv[1], 'r+b', buffering=0) as event:
        effect = bytearray(struct.pack('<Hh6xH4xHH28x', 0x50, -1, 1500, 45000, 45000))
        fcntl.ioctl(event, 0x40304580, effect)
        idx = struct.unpack_from('<h', effect, 2)[0]
        print('2. Linux force feedback — long pulse (1.5 seconds)')
        start = struct.pack('@llHHi', 0, 0, 21, idx, 1)
        if event.write(start) != len(start):
            raise SystemExit('Incomplete force feedback write.')
        print('Linux accepted the force feedback request.')
        time.sleep(1.8)
PY
