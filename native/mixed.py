"""Create a private test tool from two local Proton installations."""
from pathlib import Path
import filecmp
import shutil

# Only the 64-bit controller and audio paths used by First Light.
PARTS = {
    'x86_64-windows': ('winebus.sys', 'hidclass.sys', 'xinput1_4.dll', 'xinput1_3.dll',
                       'xinput1_2.dll', 'xinput1_1.dll', 'xinputuap.dll',
                       'mmdevapi.dll', 'winepulse.drv', 'dinput.dll', 'dinput8.dll',
                       'lsteamclient.dll'),
    'x86_64-unix': ('winebus.so', 'winepulse.so', 'lsteamclient.so'),
}
STOCK = Path('steamapps/common/Proton - Experimental')
GE = Path('compatibilitytools.d/GE-Proton11-12-x86_64')


def prepare(root, dest):
    """Never modify the installed tools. Keep all graphics components stock."""
    stock, ge = root/STOCK, root/GE
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    for tool in (stock, ge):
        print((tool/'version').read_text().strip(), flush=True)
    lib = Path('files/lib/wine')
    parts = [lib/arch/f for arch, files in PARTS.items() for f in files]
    for part in parts:
        if not all((t/part).is_file() for t in (stock, ge)):
            raise FileNotFoundError(part)
    shutil.copytree(stock, dest, symlinks=True, ignore=shutil.ignore_patterns('dist.lock','__pycache__'))
    for part in parts:
        to = dest/part
        if not to.resolve().is_relative_to(dest.resolve()) or to.is_symlink():
            raise ValueError('Unexpected library link ' + str(part))
        to.unlink()  # Stock files are read-only, replace only the private copy.
        shutil.copy2(ge/part, to)
        if not filecmp.cmp(ge/part, to, shallow=False):
            raise ValueError('Copy verification failed ' + str(part))


NAME = 'SparkPad-Experimental-20261209'
SETTINGS = {
    'PROTON_SONY_AUTO_XINPUT': '1',
    'PROTON_KEEP_SONY_AUDIO_ENDPOINT_VISIBLE': '1',
    'PROTON_SONY_WINDOWS_DEVICE_NAMES': '1',
}
MANIFEST = f'''"compatibilitytools"
{{
    "compat_tools"
    {{
        "{NAME}"
        {{
            "install_path" "."
            "display_name" "{NAME}"
            "from_oslist" "windows"
            "to_oslist" "linux"
        }}
    }}
}}
'''
# Only the next explicitly armed 007 launch may produce a local Proton log.
BASE_CONFIG = 'user_settings = ' + repr(SETTINGS) + '\n'
USER_CONFIG = BASE_CONFIG + '''
import os
import sys
from pathlib import Path

if (os.environ.get("SteamGameId") == "3768760"
        and sys.argv[1:2] in (["waitforexitandrun"], ["run"])
        and "STEAM_COMPAT_CLIENT_INSTALL_PATH" in os.environ):
    user_settings["PROTON_SONY_AUTO_XINPUT"] = "0"
    trace = Path(os.environ["STEAM_COMPAT_CLIENT_INSTALL_PATH"]).parents[2] / "sparkpad-test" / "first-light-trace"
    try:
        (trace / "next").unlink()
    except OSError:
        pass
    else:
        user_settings.update({
            "PROTON_LOG": "1",
            "PROTON_LOG_DIR": str(trace),
            "WINEDEBUG": "-all,+timestamp,+pid,+tid,+xinput,+mmdevapi,+loaddll",
            "DXVK_LOG_LEVEL": "none",
            "DXVK_NVAPI_LOG_LEVEL": "none",
            "VKD3D_DEBUG": "none",
            "VKD3D_SHADER_DEBUG": "none",
        })
'''


def install(root):
    """Install a new, version-specific tool. Never overwrite a previous build."""
    from tempfile import TemporaryDirectory
    tools = root/'compatibilitytools.d'
    dest = tools/NAME
    if (root/STOCK/'version').read_text().split()[-1] != 'experimental-11.0-20261209-x86_64':
        raise ValueError('Experimental has changed. Retest before building a new tool.')
    if (root/GE/'version').read_text().split()[-1] != 'GE-Proton11-12':
        raise ValueError('Unexpected controller library version.')
    if dest.exists() or dest.is_symlink():
        raise ValueError('Tool path already exists. Refusing to replace it.')
    with TemporaryDirectory(dir=tools.parent, prefix='sparkpad-build-') as work:
        tmp = Path(work)/NAME
        prepare(root, tmp)
        originals = tmp/'sparkpad-original-client'
        originals.mkdir()
        for client in ('x86_64-windows/lsteamclient.dll','x86_64-unix/lsteamclient.so'):
            shutil.copy2(root/STOCK/'files/lib/wine'/client, originals/Path(client).name)
        for filename, contents in [('compatibilitytool.vdf', MANIFEST), ('user_settings.py', USER_CONFIG)]:
            with (tmp/filename).open('x') as f:
                f.write(contents)
        tmp.rename(dest)
    return dest
