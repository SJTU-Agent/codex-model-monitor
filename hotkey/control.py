"""Control only the local hotkey helper. Does not start, quit or activate Codex."""
import os,sys,time,signal,subprocess
from pathlib import Path
home=Path(__file__).resolve().parent
binpath=home/'MonitorKey'
disabled=home/'disabled'
os.umask(0o077)
def live():
    try:
        pid,mode,at=(home/'health').read_text().strip().split()
        n=int(pid)
        if n<2:return None
        exe=subprocess.check_output(['/bin/ps','-p',str(n),'-o','comm='],timeout=1,stderr=subprocess.DEVNULL,text=True).strip()
        return (n,mode) if exe==str(binpath) else None
    except (ValueError,OSError,subprocess.SubprocessError):return None
def run(mode):
    if mode not in ('status','start','stop','enable','disable'):raise SystemExit(2)
    p=live()
    if mode=='enable':
        disabled.unlink(missing_ok=True)
    if mode=='disable':
        disabled.touch(mode=0o600)
    if mode in ('stop','disable'):
        if p:
            os.kill(p[0],signal.SIGTERM)
            for _ in range(25):
                if not live():break
                time.sleep(.05)
        return 'stopping' if live() else 'disabled' if disabled.exists() else 'stopped'
    if p:return p[1]
    if disabled.exists():return 'disabled'
    if mode=='status':return 'not-running'
    proc=subprocess.Popen([str(binpath)],env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin:/opt/homebrew/bin'},
        cwd=home,close_fds=True,start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(60):
        time.sleep(.04)
        p=live()
        if p:return p[1]
        if proc.poll()!=None:break
    return 'not-running'
if __name__=='__main__':print(run(sys.argv[1] if len(sys.argv)>1 else 'status'))
