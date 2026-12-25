#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
cd -- "$(dirname "$(realpath "$0")")"
dest=/usr/local/lib/sparkpad
unit=/etc/systemd/system/sparkpad@.service
rule=/etc/udev/rules.d/72-sparkpad.rules
files=(sparkpad.py LICENSE descriptors/{device.bin,configuration.bin,hid.bin,hid_report.bin,LICENSE})
verify() {
    udevadm verify autostart/72-sparkpad.rules
    systemd-analyze verify autostart/sparkpad@.service
    /usr/bin/python3 -I -B sparkpad.py --help >/dev/null
    for f in "${files[@]}"; do test -f "$f" && test ! -L "$f" || exit 1; done
}
case ${1:-status} in
    verify) verify; exit ;;
    status)
        if [[ -f $unit && -f $rule && -f $dest/sparkpad.py ]]; then
            echo 'Automatic startup installed'
            systemctl list-units --all 'sparkpad@*.service' --no-pager
        else echo 'Automatic startup not installed'; fi
        exec /usr/bin/python3 -I -B sparkpad.py status ;;
    install|remove) ;;
    *) echo "Usage: $0 install|remove|status|verify"; exit 2 ;;
esac
if (( EUID != 0 )); then
    exec sudo -- /bin/bash "$PWD/autostart.sh" "$1"
fi
umask 022
for path in "$unit" "$rule" "$dest" "$dest/descriptors" "$dest/.managed"; do
    if [[ -L $path || ( -e $path && ! -O $path ) ]]; then echo "Unsafe path: $path"; exit 1; fi
done
if [[ ! -f $dest/.managed && ( -e $unit || -e $rule || -e $dest ) ]]; then
    echo 'Unmanaged SparkPad files found. Refusing to overwrite.'; exit 1
fi
if [[ $1 == install ]]; then
    verify
    install -d -m 0755 "$dest" "$dest/descriptors"
    install -m 0644 /dev/null "$dest/.managed"
    if [[ -f $dest/sparkpad.py && ! -e $dest/before-latency.py ]] &&
        grep -q 'await asyncio.sleep(.004)' "$dest/sparkpad.py"; then
        install -m 0644 "$dest/sparkpad.py" "$dest/before-latency.py"
    fi
    for f in "${files[@]}"; do install -m 0644 "$f" "$dest/$f"; done
    install -m 0644 autostart/sparkpad@.service "$unit"
    systemctl daemon-reload
    install -m 0644 autostart/72-sparkpad.rules "$rule"
    udevadm control --reload-rules
    echo 'Installed. Power off the controller, wait five seconds and reconnect via Bluetooth.'
else
    rm -f -- "$rule"
    udevadm control --reload-rules
    systemctl stop 'sparkpad@*.service'
    rm -f -- "$unit"
    systemctl daemon-reload
    for f in "${files[@]}"; do rm -f -- "$dest/$f"; done
    rm -f -- "$dest/.managed" "$dest/before-latency.py"
    if [[ -d $dest ]]; then rmdir "$dest/descriptors" "$dest"; fi
    echo 'Removed. Reconnect the controller to restore regular Bluetooth access.'
fi
