"""Start or stop only the per-composer status label, never Codex itself."""
from pathlib import Path
import sys,os,subprocess,time,signal
root=Path(__file__).resolve().parent
binary=root/'ComposerBadge'
os.umask(0o077)
def current():
    try:
        pid,msg,t=(root/'health').read_text().strip().split()
        pid=int(pid)
        if pid<2:return None
        exe=subprocess.run(['/bin/ps','-p',str(pid),'-o','comm='],text=True,capture_output=True).stdout.strip()
        if exe==str(binary):return pid,msg
    except (OSError,ValueError):pass
    return None

def main(mode):
    live=current()
    if mode=='stop':
        if live:
            os.kill(live[0],signal.SIGTERM)
            for _ in range(25):
                if not current():break
                time.sleep(.08)
        print('stopped' if not current() else 'stopping');return
    if mode=='status' or live:
        print(live[1] if live else 'not-running');return
    if mode!='start':raise SystemExit('use start, stop, or status')
    p=subprocess.Popen([str(binary)],start_new_session=True,cwd=root,close_fds=True,
        env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin:/opt/homebrew/bin'},
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(28):
        if p.poll() is not None:
            print({2:'access-unavailable',3:'no-host'}.get(p.returncode,'not-running'));return
        time.sleep(.1)
        live=current()
        if live and live[1]!='starting':break
    print(live[1] if live else 'not-running')
if __name__=='__main__':main(sys.argv[1] if len(sys.argv)>1 else 'status')
