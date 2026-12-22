#!/opt/homebrew/bin/python3 -I -S -B
"""Launch the original bundled CLI. Only a local, opt-in desktop app server is observed."""
import os,sys
ROOT='/Applications/ChatGPT.app/Contents/Resources'
BIN=ROOT+'/codex-cli/bin/codex'
REAL=ROOT+'/codex-cli/CodexCLI.app/Contents/MacOS/codex'
args=sys.argv[1:]
if not os.path.isfile(BIN):BIN=REAL
entry=os.path.join(os.path.dirname(os.path.realpath(__file__)),'codex')
env=os.environ.copy()
for k in ('CODEX_CLI_PATH','CODEX_APP_RUNTIME_CLI_PATH'):
    if env.get(k) and os.path.realpath(env[k])==entry:
        if k=='CODEX_CLI_PATH': env.pop(k,None)
        else: env[k]=BIN
opted=env.pop('CODEX_LOCAL_MODEL_MONITOR','')=='observe-v2'
def plain():
    os.execve(BIN,[BIN]+args,env)
if not (opted and 'app-server' in args and '--analytics-default-enabled' in args and
        not any(a in args for a in ('--print-startup-config','--startup-oauth','--listen','proxy','daemon','generate-ts','generate-json-schema'))):
    plain()
# Preserve the working directories passed by this desktop build for bundled
# browser helpers. Unknown versions simply use their own argument list.
home=os.path.abspath(env.get('CODEX_HOME') or os.path.expanduser('~/.codex'))
helper=os.path.join(os.path.dirname(entry),'desktop_observe.py')
base=os.path.join(home,'model-guard')
if (os.path.realpath(base)!=os.path.realpath(os.path.dirname(os.path.dirname(entry)))
    or os.path.exists(os.path.join(base,'diagnostics.off')) or not os.path.isfile(helper)
    or not os.path.isfile(os.path.join(base,'guard.py'))):plain()
try:
    import socket
    sys.path.insert(0,base)
    from evidence import join_key
    join_key(__import__('pathlib').Path(base))
    # Restore the three bundled tool CWD options observed on this build
    # when the desktop path override omits them. Never override caller flags.
    import plistlib
    node=ROOT+'/cua_node/bin/node_repl'
    try:
        with open(ROOT+'/../Info.plist','rb') as f:
            version=str(plistlib.load(f).get('CFBundleVersion',''))
    except Exception:version=''
    import compat
    if not compat.diagnostic():plain()
    if (version=='46709' and os.path.isfile(node) and
        '--mcp-launch-cwd' not in args and '--plugin-mcp-launch-cwd' not in args and
        'features.code_mode_host=true' in args and home==os.path.expanduser('~/.codex')):
        args=args+['--plugin-mcp-launch-cwd','unified-computer-use@openai-bundled','cua_repl',home,
            '--mcp-launch-cwd','node_repl',node,home,
            '--mcp-launch-cwd','artifact_session',node,home]
    # Pipe only the diagnostic stream. The original stdin and stdout stay
    # attached to the app and the server keeps the process ID of this shim.
    reader,writer=socket.socketpair()
    writer.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,256*1024)
    writer.setblocking(False)
    old=env.get('RUST_LOG','warn')
    child_env={**env,'LOG_FORMAT':'json','RUST_LOG':old+',tungstenite::protocol=trace,tungstenite::protocol::frame=off,codex_api::sse::responses=trace'}
    observer_env={k:v for k,v in env.items() if k in ('HOME','TMPDIR','LANG','USER','PATH','CODEX_HOME')}
    pid=os.fork()
except Exception:
    plain()
if pid==0:
    try:
        writer.close()
        os.dup2(reader.fileno(),0)
        null=os.open(os.devnull,os.O_WRONLY)
        os.dup2(null,1);os.dup2(null,2)
        os.closerange(3,65536)
        os.execve(sys.executable,[sys.executable,'-I','-S','-B',helper,str(os.getppid())],observer_env)
    except BaseException:os._exit(0)
reader.close()
try:
    os.dup2(writer.fileno(),2)
    writer.close()
except Exception:plain()
os.execve(BIN,[BIN]+args,child_env)
