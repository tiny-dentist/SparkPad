"""Enable or remove a one-session controller return trace for the local 007 tool."""
import argparse
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from client import require_idle
from mixed import NAME, USER_CONFIG
from returns import FILTER, filter_registry
from slots import TRACE, arm

ROOT = Path.home()/'snap/steam/common/.local/share/Steam'
REG = ROOT/'steamapps/compatdata/3768760/pfx/user.reg'
CONF = ROOT/'compatibilitytools.d'/NAME/'user_settings.py'
MARK = TRACE.parent/'next'
CONFIG = USER_CONFIG + f'''
if user_settings.get("PROTON_LOG") == "1":
    reg = Path(os.environ["STEAM_COMPAT_DATA_PATH"])/"pfx/user.reg"
    if {FILTER!r} in reg.read_bytes():
        user_settings["WINEDEBUG"] = "-all,+timestamp,+pid,+tid,007FirstLight.exe:+relay,007FirstLight.exe:+loaddll"
'''

def write(p,old,new):
    if p.resolve()!=p or p.read_bytes()!=old:
        raise ValueError('Unexpected path or concurrent change')
    with NamedTemporaryFile(dir=p.parent,delete=False) as handle:
        tmp=Path(handle.name)
        handle.write(new)
        os.fchmod(handle.fileno(),p.stat().st_mode & 0o777)
    try:
        require_idle()
        if p.read_bytes()!=old:
            raise ValueError('File changed')
        tmp.replace(p)
    finally:
        tmp.unlink(missing_ok=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['arm','clean'])
    args=parser.parse_args()
    if os.geteuid()==0: raise SystemExit('Run as the desktop user.')
    require_idle()
    reg=REG.read_bytes()
    standard=USER_CONFIG.encode()
    tracing=CONFIG.encode()
    if args.action=='arm':
        if CONF.read_bytes()!=standard or MARK.exists():
            raise ValueError('Unexpected configuration or pending trace')
        filtered=filter_registry(reg)
        compile(CONFIG,'user_settings.py','exec')
        write(REG,reg,filtered)
        try:
            write(CONF,standard,tracing)
            arm()
        except BaseException:
            if CONF.read_bytes()==tracing: write(CONF,tracing,standard)
            write(REG,filtered,reg)
            raise
        print('One session armed')
    else:
        if CONF.read_bytes()!=tracing or reg.count(FILTER)!=1:
            raise ValueError('Unexpected settings. Check the trace filter manually.')
        MARK.unlink(missing_ok=True)
        write(CONF,tracing,standard)
        write(REG,reg,reg.replace(FILTER,b''))
        print('Trace filter removed')
if __name__=='__main__':
    main()
