"""Windows log-only dashboard. No persistent credentials or client settings."""
from pathlib import Path
import ctypes
import os
import secrets
import socket
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT/'inside'), str(ROOT)]
import compat
import service


def listen(home):
    compat.check_schema(home)
    server = service.Local(('127.0.0.1', 0), service.Web, bind_and_activate=False)
    try:
        server.allow_reuse_address = False
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            server.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        server.server_bind()
        server.server_activate()
        ticket = secrets.token_urlsafe(32)
        service.configure(dict(port=server.server_port, key=secrets.token_urlsafe(32), thread=''), home, ticket)
        service.last = time.monotonic()
        return server, service.origin + '/?view=shortcut&platform=windows#hk.' + ticket
    except BaseException:
        server.server_close()
        raise


def main():
    home = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').expanduser()
    if not home.is_absolute() or str(home).startswith('\\\\'):
        raise ValueError('Local absolute path required')
    server, url = listen(home)
    with server:
        os.startfile(url)
        server.timeout = 2
        while time.monotonic() - service.last < 180:
            server.handle_request()


if __name__ == '__main__':
    try:
        main()
    except (sqlite3.Error, ValueError):
        ctypes.windll.user32.MessageBoxW(None, '未找到兼容的本地会话库。请在 Codex 完成一次本地对话再打开。需要 state 和 thread_history 数据库。', 'Codex Model Monitor', 48)
    except Exception:
        ctypes.windll.user32.MessageBoxW(None, '无法打开本机面板。请检查默认浏览器和本地访问权限。', 'Codex Model Monitor', 16)
