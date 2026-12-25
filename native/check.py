#!/usr/bin/env python3
"""Run the standalone native test in a temporary copy of First Light's prefix."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
base = Path.home()/'snap/steam/common/sparkpad-test'
source = base.parent/'.local/share/Steam/steamapps/compatdata/3768760/pfx'


def controller():
    objects = json.loads(subprocess.check_output(['pw-dump']))
    sinks = {}
    for obj in objects:
        if obj.get('type') != 'PipeWire:Interface:Node':
            continue
        props = obj['info']['props']
        if (props.get('media.class') == 'Audio/Sink'
                and 'usb-Sony_Interactive_Entertainment_DualSense' in props.get('node.name', '')
                and str(props.get('audio.channels')) == '4'):
            sinks[str(obj['id'])] = props['object.serial']
    if len(sinks) != 1:
        raise SystemExit('Expected one four-channel DualSense playback node.')
    return next(iter(sinks.items()))


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('mode', choices=('pnp','pnp-clean','inspect', 'identity', 'identity-buttons', 'coexist', 'init3', 'coexist-effects', 'automatic', 'effects', 'combined', 'hands-on'), default='inspect', nargs='?')
    args.add_argument('--full-level', action='store_true', help='Temporarily raise only DualSense volume')
    args.add_argument('--profile',choices=['stock','client','mixed','installed','installed-native','ge','ge-audio','ge-native'],default='stock')
    args.add_argument('--slot-results', action='store_true', help='Trace XInput return codes in this temporary prefix')
    opts = args.parse_args()
    if os.geteuid() == 0:
        raise SystemExit('Start as the logged-in user without sudo.')
    if not (source/'system.reg').is_file():
        raise SystemExit('No installed First Light prefix. No game will be started.')
    devices = list(Path('/sys/devices/platform').glob('vhci_hcd.*/usb*/*/*/0003:054C:0CE6.*/hidraw/hidraw*'))
    if len(devices) != 1:
        raise SystemExit('Start SparkPad before running this check.')
    if not (here/'probe.exe').is_file() or any((here/f).stat().st_mtime > (here/'probe.exe').stat().st_mtime for f in ('probe.c','pnp.h','build.sh')):
        subprocess.run([here/'build.sh'],check=True)
    node, serial = controller()
    volume = subprocess.check_output(['wpctl','get-volume',node],text=True).split()[1]
    base.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='check-',dir=base) as work:
        tmp = Path(work)
        print('Preparing isolated Windows controller test...',flush=True)
        shutil.copytree(source,tmp/'pfx',symlinks=True)
        for name in ('version', 'config_info', 'tracked_files'):
            if (source.parent/name).is_file():
                shutil.copyfile(source.parent/name,tmp/name)
        print('Proton profile:', opts.profile, flush=True)
        if opts.profile == 'client':
            from mixed import NAME, GE
            root = source.parents[3]
            shutil.copytree(root/'compatibilitytools.d'/NAME, tmp/'tool', symlinks=True)
            for part in ('x86_64-windows/lsteamclient.dll','x86_64-unix/lsteamclient.so'):
                rel = Path('files/lib/wine')/part
                to = tmp/'tool'/rel
                if to.is_symlink() or not to.resolve().is_relative_to(tmp.resolve()):
                    raise SystemExit('Unexpected link')
                to.unlink()
                shutil.copy2(root/GE/rel, to)
        if opts.profile == 'mixed':
            from mixed import prepare, USER_CONFIG
            prepare(source.parents[3], tmp/'tool')
            with (tmp/'tool/user_settings.py').open('x') as f:
                f.write(USER_CONFIG)
        if opts.mode == 'pnp-clean':
            from legacy import filtered
            reg = tmp/'pfx/system.reg'
            if reg.resolve() != reg:
                raise SystemExit('Unexpected prefix link')
            reg.write_bytes(filtered(reg.read_bytes()))
        if opts.slot_results:
            from returns import configure
            configure(tmp)
        adjust = opts.full_level and opts.mode in ('combined', 'coexist-effects', 'automatic', 'hands-on', 'effects')
        try:
            if adjust:
                if controller() != (node,serial):
                    raise SystemExit('Controller audio device changed.')
                subprocess.run(['wpctl','set-volume',node,'1.0'],check=True)
            proc = subprocess.run([here/'run.sh',tmp.name,opts.profile,opts.mode,'results' if opts.slot_results else 'normal'])
            raise SystemExit(proc.returncode)
        finally:
            if adjust:
                if controller() == (node,serial):
                    subprocess.run(['wpctl','set-volume',node,volume],check=True)
                    print('Controller volume restored to',volume)


if __name__ == '__main__':
    main()
