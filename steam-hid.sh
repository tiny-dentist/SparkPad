#!/bin/bash
# DGX Spark: grant the Steam Snap access to standard DualSense USB/IP HID only.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
rule=/etc/udev/rules.d/69-sparkpad-steam.rules
pattern='/devices/platform/vhci_hcd.*/usb*/*/0003:054C:0CE6.*/hidraw/hidraw*'
content="SUBSYSTEM==\"hidraw\", DEVPATH==\"$pattern\", TAG+=\"snap_steam_steam\""
shopt -s nullglob
pads=()
for sys in /sys/class/hidraw/hidraw*; do
    devpath=$(udevadm info -q path -p "$sys")
    if [[ $devpath == $pattern ]]; then pads+=("$sys"); fi
done
case ${1:-} in
    rule) echo "$content"; exit ;;
    check)
        if (( EUID == 0 )); then echo "Run check without sudo."; exit 1; fi
        if (( ${#pads[@]} != 1 )); then echo "Start SparkPad with one virtual USB DualSense."; exit 1; fi
        node=/dev/${pads[0]##*/}
        echo "Testing $node in Steam Snap"
        udevadm info -q property -p "${pads[0]}" | grep '^CURRENT_TAGS=' || true
        exec snap run --shell steam -c '
export FEX_SERVERSOCKETPATH=$SNAP_USER_COMMON/.fex-emu/FEXServer.Socket
export FEX_APP_CONFIG_LOCATION=$SNAP_USER_COMMON/fex_config/
export FEX_ROOTFS=$SNAP_USER_COMMON/x86_rootfs/
exec "$SNAP/usr/bin/FEX" /usr/bin/python3 -u - "$1"
' sparkpad "$node" <<'PY'
import os, fcntl, struct, sys, select
try:
    fd = os.open(sys.argv[1], os.O_RDWR | os.O_NONBLOCK)
except OSError as exc:
    raise SystemExit(f"Steam HID open failed: {exc}")
info = bytearray(8)
fcntl.ioctl(fd, 0x80084803, info)
bus, vendor, product = struct.unpack('=IHH', info)
if (bus, vendor, product) != (3, 0x054c, 0x0ce6):
    raise SystemExit('Unexpected HID identity')
if not select.select([fd], [], [], 2)[0]:
    raise SystemExit('HID open succeeded, no input reports received')
report = os.read(fd, 1024)
if len(report) != 64 or report[0] != 1:
    raise SystemExit('Unexpected input format')
print('PASS: Steam Snap opened USB 054c:0ce6 read/write and received a 64-byte input report.')
PY
        ;;
    install|remove) ;;
    *) echo "Usage: $0 install|check|remove|rule"; exit 2 ;;
esac
if (( EUID != 0 )); then
    sudo -- /bin/bash "$(realpath "$0")" "$1"
    if [[ $1 == install && ${#pads[@]} == 1 ]]; then exec "$0" check; fi
    exit 0
fi
if [[ -L $rule || ( -e $rule && $(cat "$rule") != "$content" ) ]]; then
    echo "Refusing to replace an unrelated file at $rule"; exit 1
fi
if [[ $1 == install ]]; then
    grep -q 'TAG=="snap_steam_steam".*snap-device-helper' /etc/udev/rules.d/70-snap.steam.rules ||
        { echo 'Steam Snap device helper rule missing.'; exit 1; }
    tmp=$(mktemp -d)
    trap 'rm -f "$tmp/69-sparkpad-steam.rules"; rmdir "$tmp"' EXIT
    echo "$content" > "$tmp/69-sparkpad-steam.rules"
    udevadm verify "$tmp/69-sparkpad-steam.rules"
    install -m 0644 "$tmp/69-sparkpad-steam.rules" "$rule"
else
    rm -f "$rule"
fi
udevadm control --reload-rules
for sys in "${pads[@]}"; do
    udevadm trigger --action=change --settle "$sys"
done
echo "$1 complete. Restart Steam to refresh its device access."
