"""Fresh installs only. No edits to Codex preferences, hooks, app bundle or login items."""
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
CONFIG = HOME / '.codex'
INSTALL = CONFIG / 'model-guard'
sys.path.insert(0, str(ROOT/'runtime' if (ROOT/'runtime').is_dir() else ROOT))
import compat
import sqlite3


def interpreter(stage):
    py = stage/'python/bin/python3'
    return str(py) if py.is_file() else '/opt/homebrew/bin/python3'
BUNDLE = Path('/Applications/ChatGPT.app/Contents')
DOMAIN = 'gui/' + str(os.getuid())
MARKER = '.codex-model-monitor'
SOURCE = {
    'runtime': ['compat.py', 'guard.py', 'behavior.py', 'evidence.py', 'profiles.json', 'passive.py', 'trace_codec.py',
                'licenses/is-gpt-nerfed.txt', 'licenses/codex-monitor.txt',
                'licenses/codex-routing-detector.txt', 'licenses/modeltrace.txt',
                'inside/checks.js', 'inside/modeltrace-core.mjs', 'inside/modeltrace-bank.json',
                'compact/mini.py', 'compact/control.py', 'desktop/codex',
                'desktop/desktop_entry.py', 'desktop/desktop_observe.py',
                'inside/service.py', 'inside/reader.py', 'inside/diagnosis.py',
                'inside/mark.svg', 'inside/ui.js', 'inside/index.html', 'inside/screen.css'],
    'auto': ['session.py', 'preflight.py'],
    'hotkey': ['control.py', 'route.py'],
}
NATIVE = {
    'compact/ComposerBadge': ['/usr/bin/swiftc', '-swift-version', '5', '-O', 'runtime/compact/main.swift'],
    'hotkey/MonitorKey': ['/usr/bin/swiftc', '-swift-version', '5', '-O', 'hotkey/Shortcut.swift'],
    'auto/codex': ['/usr/bin/clang', '-O2', '-Wall', '-Wextra', '-fobjc-arc', '-framework',
                   'Foundation', 'auto/entry.m'],
}


def private_dir(path):
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise RuntimeError(f'Expected a private directory owned by you: {path}')


def copy_sources(stage):
    private_dir(stage)
    for source, names in SOURCE.items():
        for name in names:
            src = ROOT / source / name
            dest = stage / name if source == 'runtime' else stage / source / name
            if src.is_symlink() or not src.is_file() or src.resolve() != src:
                raise RuntimeError('Unexpected source: ' + name)
            dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if src.suffix == '.py':
                compile(src.read_bytes(), name, 'exec')
            with dest.open('xb') as out:
                out.write(src.read_bytes())
            dest.chmod(0o700 if name == 'desktop/codex' else 0o600)


def compile_native(stage):
    for target, cmd in NATIVE.items():
        dest = stage / target
        subprocess.run([*cmd, '-o', dest], check=True, cwd=ROOT)
        dest.chmod(0o700)
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', '--identifier',
                        'local.codexmodelmonitor.' + dest.name, dest], check=True)
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', dest], check=True)


def choose_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def initialize(stage):
    """Generate credentials only in the new private install, never in the build tree."""
    private_dir(stage)
    port = choose_port()
    label = 'local.codexmodelmonitor.panel.' + secrets.token_hex(8)
    conf = dict(port=port, key=secrets.token_urlsafe(32), thread='')
    job = dict(Label=label, ProcessType='Background',
               ProgramArguments=[interpreter(stage), '-I', '-S', '-B', str(stage / 'inside/service.py')],
               StandardErrorPath='/dev/null', StandardOutPath='/dev/null',
               Sockets={'Panel':dict(SockFamily='IPv4', SockNodeName='127.0.0.1',
                                      SockType='stream', SockServiceName=str(port))})
    for name, payload in [('join.key', secrets.token_bytes(32)),
                          ('inside/private.json', json.dumps(conf).encode()),
                          ('inside/panel.plist', plistlib.dumps(job)),
                          (MARKER, label.encode())]:
        with (stage / name).open('xb') as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(payload)
    (stage / 'hotkey/claims').mkdir(mode=0o700)


def fresh(stage, native=compile_native):
    # Atomic mkdir refuses both an existing install and a dangling symlink.
    stage.mkdir(mode=0o700)
    try:
        copy_sources(stage)
        native(stage)
        initialize(stage)
    except BaseException:
        shutil.rmtree(stage)
        raise


def owned(stage):
    private_dir(stage)
    marker = stage / MARKER
    if marker.is_symlink() or not marker.is_file():
        raise RuntimeError('This install was not created by this manager. Nothing changed.')
    label = marker.read_text()
    if not re.fullmatch(r'local\.codexmodelmonitor\.panel\.[0-9a-f]{16}', label):
        raise RuntimeError('Unrecognized panel label.')
    conf = stage / 'inside/panel.plist'
    job = plistlib.loads(conf.read_bytes())
    if (conf.is_symlink() or job.get('Label') != label or
            job.get('ProgramArguments') != [interpreter(stage), '-I', '-S', '-B', str(stage / 'inside/service.py')] or
            job.get('Sockets', {}).get('Panel', {}).get('SockNodeName') != '127.0.0.1'):
        raise RuntimeError('Unexpected panel definition.')
    return DOMAIN + '/' + label


def command(*args, check=True):
    return subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=check, timeout=12)


def control(script, action):
    result = subprocess.run([interpreter(INSTALL), '-I', '-B', '-S', INSTALL / script, action],
                            text=True, capture_output=True, check=True, timeout=12)
    print(script.split('/')[0], result.stdout.strip())
    return result.stdout.strip()


def bundle_check():
    if not compat.desktop(BUNDLE):
        raise RuntimeError('未找到兼容的 /Applications/ChatGPT.app，请确认已安装 Codex。')
    try:
        compat.check_schema(CONFIG)
    except sqlite3.Error as exc:
        raise RuntimeError('请先在 Codex 完成一次本地对话。数据缺失、被占用或结构不兼容。' + str(exc)) from exc


def main(action):
    os.umask(0o077)
    if sys.platform != 'darwin':
        raise RuntimeError('Desktop builds require macOS. Try make demo or make test.')
    if action == 'build':
        out = ROOT / 'build'
        out.mkdir(mode=0o700, exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=out, prefix='model-guard-'))
        copy_sources(stage)
        compile_native(stage)
        print('Built', stage.relative_to(ROOT), 'without activation or credentials.')
        return
    if os.getuid() == 0 or INSTALL.resolve() != INSTALL or not CONFIG.is_dir():
        raise RuntimeError('Use your own account with an existing, non-symlinked ~/.codex directory.')
    if action == 'install':
        if INSTALL.exists() or INSTALL.is_symlink():
            raise RuntimeError('Existing ~/.codex/model-guard preserved. This installer supports fresh installs only.')
        if not os.access(interpreter(INSTALL), os.X_OK) or os.environ.get('CODEX_HOME', str(CONFIG)) != str(CONFIG):
            raise RuntimeError('Check Homebrew Python and the default CODEX_HOME.')
        bundle_check()
        fresh(INSTALL)
        print('Installed privately. Run make start to load the panel for this login session.')
        return
    job = owned(INSTALL)
    loaded = command('/bin/launchctl', 'print', job, check=False).returncode == 0
    if action == 'start':
        bundle_check()
        if not loaded:
            command('/bin/launchctl', 'bootstrap', DOMAIN, INSTALL / 'inside/panel.plist')
        command('/bin/launchctl', 'print', job)
        for folder in ('hotkey','compact'):
            control(folder + '/control.py', 'start')
    elif action == 'status':
        print('panel', 'loaded' if loaded else 'unloaded')
        control('auto/session.py', 'status')
        control('hotkey/control.py', 'status')
        control('compact/control.py', 'status')
    elif action in ('enable','disable'):
        if action == 'enable' and not loaded:
            raise RuntimeError('Start the panel with make start first.')
        control('auto/session.py', action)
    elif action in ('stop','archive'):
        if action == 'archive':
            for file in (CONFIG/'config.toml',CONFIG/'hooks.json'):
                if file.is_file() and 'model-guard/guard.py' in file.read_text():
                    raise RuntimeError('Remove the optional monitor hooks first. See docs/install.md.')
            if command('/usr/bin/pgrep', '-x', 'ChatGPT', check=False).returncode == 0:
                raise RuntimeError('Archive only after the desktop app has exited normally.')
        control('auto/session.py','disable')
        for folder in ('hotkey','compact'):
            if control(folder+'/control.py', 'stop')!='stopped':
                raise RuntimeError('A monitor helper is still stopping. Retry later.')
        if loaded:
            command('/bin/launchctl', 'bootout', job)
        if action=='archive':
            backup = CONFIG / ('monitor-backup-' + str(int(time.time())) + '-' + secrets.token_hex(3))
            INSTALL.rename(backup)
            print('Kept the private backup in', backup)
    else:
        raise RuntimeError('Run make help to see commands.')


if __name__ == '__main__':
    try:
        main(sys.argv[1] if len(sys.argv)==2 else '')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
