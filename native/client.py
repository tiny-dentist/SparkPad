"""Switch only SparkPad's x64 Steam interface pair. Keep Steam running and 007 closed."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

if __package__:
    from .mixed import NAME, GE, MANIFEST
else:
    from mixed import NAME, GE, MANIFEST

# Installed Experimental build from Dec 9 and GE 11-12, respectively.
FILES = {
    'x86_64-windows/lsteamclient.dll': (
        '501bb48c3af607427d060486239b63260cec7e3eaf015531579f63487c7b2e8f',
        '43fb2ab67575534dea44644b00f271df5ef223e05437a2700fcb3dabb1828621'),
    'x86_64-unix/lsteamclient.so': (
        'e89f93a1d52d650b8376ae883e18d46950720eb49e50c9accaf7347c790c3079',
        '8a59ce3d121f42aa9fe3f96bfd2fedd96252db294a05dc4e9a820df802bb4f58'),
}


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def require_idle():
    for path in Path('/proc').glob('[0-9]*/comm'):
        try:
            if path.stat().st_uid == os.getuid() and path.read_text(errors='replace').strip().lower().startswith(
                    ('007firstlight', 'wineserver', 'winedevice')):
                raise SystemExit('Exit 007 and let Wine finish before switching libraries.')
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue


def switch(root, action):
    tool = root/'compatibilitytools.d'/NAME
    if tool.is_symlink() or (tool/'compatibilitytool.vdf').read_text() != MANIFEST:
        raise ValueError('Unexpected tool directory or manifest.')
    libs = tool/'files/lib/wine'
    backup = tool/'sparkpad-original-client'
    paths = [libs/key for key in FILES]
    if any(p.resolve() != p.absolute() for p in paths) or backup.is_symlink():
        raise ValueError('Unexpected library or backup link.')
    before = tuple(map(digest, paths))
    versions = list(zip(*FILES.values()))
    if before not in versions:
        raise ValueError('Unexpected library versions. No changes made.')
    current = versions.index(before)
    if action == 'status' or current == int(action == 'apply'):
        return current
    require_idle()
    if not current and not backup.exists():
        with tempfile.TemporaryDirectory(dir=tool) as tmp:
            saved = Path(tmp)/'backup'
            saved.mkdir()
            for p in paths:
                shutil.copy2(p, saved/p.name)
            saved.rename(backup)
    originals = [backup/p.name for p in paths]
    if tuple(map(digest, originals)) != versions[0]:
        raise ValueError('Original files missing or changed.')
    source = originals if current else [root/GE/'files/lib/wine'/k for k in FILES]
    with tempfile.TemporaryDirectory(dir=tool) as tmp:
        staged = [Path(tmp)/p.name for p in paths]
        for src, dst in zip(source, staged):
            shutil.copy2(src, dst)
        if tuple(map(digest, staged)) != versions[1-current]:
            raise ValueError('Source pair does not match the tested version.')
        require_idle()
        if tuple(map(digest, paths)) != before:
            raise ValueError('Files changed concurrently.')
        replaced = []
        try:
            for src, dst in zip(staged, paths):
                old = Path(tmp)/(dst.name+'.old')
                shutil.copy2(dst, old)
                src.replace(dst)
                replaced.append((old, dst))
            if tuple(map(digest, paths)) != versions[1-current]:
                raise ValueError('Verification failed.')
        except BaseException:
            for old, dst in reversed(replaced):
                old.replace(dst)
            raise
    return 1-current


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status','apply','restore'))
    args = parser.parse_args()
    if os.geteuid() == 0:
        raise SystemExit('Run as the desktop user.')
    root = Path.home()/'snap/steam/common/.local/share/Steam'
    try:
        state = switch(root, args.action)
    except (OSError, ValueError) as e:
        raise SystemExit(str(e))
    print('SparkPad Steam interface:', ('Experimental', 'GE 11-12 with Sony slot mapping')[state])
