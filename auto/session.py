"""Original icon integration, limited to this macOS GUI user environment.
Changing the setting has no effect on an already running desktop or server.
No app launch, credential access or model requests. Only the CLI path is set.
"""
from pathlib import Path
import os,sys,time,json,subprocess,stat,plistlib,sqlite3
os.umask(0o077)
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
BIN=HERE/'codex'
OFF=HERE/'disabled'
APP=Path('/Applications/ChatGPT.app/Contents')
sys.path.insert(0,str(BASE/'runtime' if (BASE/'runtime').is_dir() else BASE))
import compat
PY=str(BASE/'python/bin/python3') if (BASE/'python/bin/python3').is_file() else '/opt/homebrew/bin/python3'
KEY='CODEX_CLI_PATH'
def ctl(*args):
    p=subprocess.run(['/bin/launchctl',*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,timeout=2,check=False,text=True)
    if p.returncode!=0 and not (args[0]=='getenv' and p.returncode==113):
        raise RuntimeError('unable to inspect or set this GUI session')
    return p.stdout.rstrip('\n')
def eligible():
    if os.geteuid()==0 or HERE!=Path.home()/'.codex/model-guard/auto':
        return 'directory'
    for f in (HERE,BASE,BIN,HERE/'preflight.py',Path(__file__)):
        st=f.lstat()
        if st.st_uid!=os.getuid() or st.st_mode & 0o077 or not (stat.S_ISDIR(st.st_mode) if f in (HERE,BASE) else stat.S_ISREG(st.st_mode)):
            return 'permissions'
    if not os.access(BIN,os.X_OK):return 'adapter'
    if (BASE/'diagnostics.off').exists():return 'diagnostics-disabled'
    if not compat.diagnostic(APP):
        return 'version'
    if not all(os.access(p,os.X_OK) for p in (PY,APP/'Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex',
                                               APP/'Resources/codex-cli/bin/codex',BASE/'desktop/codex')):
        return 'dependency'
    if ctl('getenv','CODEX_APP_SERVER_USE_LOCAL_DAEMON')=='1':return 'existing-daemon'
    if ctl('getenv','CODEX_LOCAL_MODEL_MONITOR'):return 'existing-monitor'
    home=ctl('getenv','CODEX_HOME')
    if home and Path(home).resolve()!=BASE.parent:return 'custom-home'
    return ''
def channel():
    db=BASE/'reports-v2.sqlite'
    if db.is_symlink() or not db.exists():return 'offline'
    try:
        conn=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=.1)
        try:
            r=conn.execute('select pulse,frames,last_source from health order by start desc limit 1').fetchone()
            if r and 0<=time.time()-r[0]<10:
                return r[2] if r[1] and r[2] in ('WS','SSE') else 'heartbeat'
        finally:conn.close()
    except sqlite3.Error:return 'unavailable'
    return 'offline'
def switch(on):
    mine=str(BIN)
    if not on:
        # A stale GUI process may still have inherited our old path.
        OFF.touch(mode=0o600,exist_ok=True)
        if ctl('getenv',KEY)==mine:ctl('unsetenv',KEY)
        if ctl('getenv',KEY)==mine:raise RuntimeError('GUI override could not be removed')
        return
    reason=eligible()
    if reason:raise RuntimeError(reason)
    if ctl('getenv',KEY) not in ('',mine):raise RuntimeError('an existing CLI preference was preserved')
    before=OFF.exists()
    if before:OFF.unlink()
    installed=False
    try:
        env=dict(HOME=str(Path.home()),PATH='/usr/bin:/bin:/opt/homebrew/bin')
        for cmd in (['/usr/bin/codesign','--verify','--strict',str(BIN)],
                    [PY,'-ISB',str(HERE/'preflight.py'),'--check']):
            subprocess.run(cmd,timeout=4,env=env,check=True,stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        value=ctl('getenv',KEY)
        if not value:
            ctl('setenv',KEY,mine);installed=True
        elif value!=mine:raise RuntimeError('a later CLI preference was preserved')
        if ctl('getenv',KEY)!=mine:raise RuntimeError('GUI value was not retained')
    except Exception:
        if before:OFF.touch(mode=0o600)
        if installed and ctl('getenv',KEY)==mine:ctl('unsetenv',KEY)
        raise
def status():
    value=ctl('getenv',KEY)
    s='disabled' if OFF.exists() else 'other-override' if value and value!=str(BIN) else 'unset' if not value else eligible() or 'armed'
    return dict(original_icon=s,current_channel=channel())
def main():
    if len(sys.argv)>2:raise SystemExit(2)
    mode=sys.argv[1] if len(sys.argv)>1 else 'status'
    if mode not in ('enable','disable','status'):raise SystemExit('use enable, disable, or status')
    if mode!='status':switch(mode=='enable')
    print(json.dumps(status()))
if __name__=='__main__':main()
