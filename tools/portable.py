"""Entry point for the zipped macOS installer. Only run from its extracted payload."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manage as m


def install(payload, dest):
    dest.mkdir(mode=0o700)
    try:
        for item in payload.iterdir():
            if item.is_dir():
                shutil.copytree(item, dest/item.name)
            else:
                shutil.copyfile(item, dest/item.name)
        for path in dest.rglob('*'):
            path.chmod(0o700 if path.is_dir() or os.access(path, os.X_OK) else 0o600)
        for name in (*m.NATIVE, 'desktop/codex', 'python/bin/python3'):
            if not m.compat.executable(dest/name):
                raise RuntimeError('安装包不完整，请重新下载。')
        m.initialize(dest)
        m.owned(dest)
    except BaseException:
        shutil.rmtree(dest)
        raise


def run(action):
    os.umask(0o077)
    if action == 'check':
        import ssl, sqlite3, hashlib
        assert ssl.OPENSSL_VERSION and sqlite3.sqlite_version and hashlib.sha256()
        return
    if action not in ('enable', 'basic', 'stop'):
        raise ValueError('未知操作')
    if (os.getuid() == 0 or m.INSTALL.resolve() != m.INSTALL or not m.CONFIG.is_dir()
            or os.environ.get('CODEX_HOME', str(m.CONFIG)) != str(m.CONFIG)):
        raise RuntimeError('请用当前用户先打开 Codex，在默认目录完成一次本地对话。')
    if m.INSTALL.exists():
        m.owned(m.INSTALL)
        if not (m.INSTALL/'tools/portable.py').is_file():
            raise RuntimeError('已保留原有安装，请用原安装方式管理。')
    elif action != 'stop':
        m.bundle_check()
        install(m.ROOT, m.INSTALL)
    if action == 'stop':
        m.main('stop')
        print('监控已停止。已运行的诊断进程会在 Codex 正常退出后结束。')
        return
    m.main('start')
    if action == 'enable':
        try:
            m.main('enable')
        except (OSError, RuntimeError, subprocess.SubprocessError):
            print('本次未能启用诊断。请检查 CLI 接口、现有启动设置或目录权限。面板可独立使用。')
        else:
            print('已配置诊断。下次正常打开 Codex 后，请用一轮对话确认是否收到 WS 或 SSE 回报。')
    else:
        if (m.INSTALL/'auto/disabled').exists() or not m.compat.diagnostic():
            print('仅启动面板，保留现有启动设置。')
        else:
            print('已启动面板，未更改已有诊断设置。')
    print('Codex 在前台时按 ⌥ M。重新登录 Mac 后可再次打开此安装器启动。')


if __name__ == '__main__':
    try:
        run(sys.argv[1])
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
