"""Offline readiness check for the original icon integration. No app launch."""
import os, stat, sys, subprocess
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
os.umask(0o077)
def safe(p,directory=False):
    st=p.lstat()
    return st.st_uid==os.getuid() and not (st.st_mode & 0o022) and (stat.S_ISDIR if directory else stat.S_ISREG)(st.st_mode)
def ready():
    if (BASE/'auto/disabled').exists() or (BASE/'diagnostics.off').exists():return False
    if BASE!=(Path.home()/'.codex/model-guard').resolve() or not safe(BASE,True):return False
    for folder in ('desktop','auto'):
        if not safe(BASE/folder,True):return False
    for item in ('desktop/codex','desktop/desktop_entry.py','desktop/desktop_observe.py','guard.py','evidence.py','trace_codec.py','join.key'):
        if not safe(BASE/item) or not os.access(BASE/item,os.R_OK):return False
    if not os.access(BASE/'desktop/codex',os.X_OK):return False
    sys.path.insert(0,str(BASE/'desktop'))
    import desktop_observe
    return desktop_observe.check()
def badge():
    # The already installed, single-instance label is independent of capture.
    # This program does not request Accessibility or ask macOS to open a client.
    folder=BASE/'compact'
    program=folder/'ComposerBadge'
    if not safe(folder,True) or not safe(program) or not os.access(program,os.X_OK):return
    subprocess.Popen([str(program)],cwd=folder,env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin:/opt/homebrew/bin'},
        close_fds=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
def hotkey():
    root=BASE/'hotkey'
    program=root/'MonitorKey'
    if (root/'disabled').exists() or not safe(root,True) or not safe(program) or not os.access(program,os.X_OK):return
    subprocess.Popen([str(program)],cwd=root,env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin:/opt/homebrew/bin'},
        close_fds=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
def main():
    try:
        if not ready():return 1
    except Exception:return 1
    if len(sys.argv)==1:
        try:hotkey()
        except Exception:pass
        try:badge()
        except Exception:pass
    return 0
if __name__=='__main__':sys.exit(main())
