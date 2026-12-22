"""Local, read-only capability checks. Build numbers are not protocol versions."""
import mmap
import os
from pathlib import Path
import plistlib
import sqlite3
from contextlib import closing

APP = Path('/Applications/ChatGPT.app/Contents')
CLI = 'Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex'
TURN_COLUMNS = 'thread_id,turn_id,rollout_ordinal,root_turn_id,status,started_at,completed_at,rollout_byte_offset,rollout_end_byte_offset,first_user_item_id,final_agent_item_id'
SCHEMA = {
    'state': {
        'threads': 'id,name,title,agent_nickname,agent_role,agent_path,thread_source,rollout_path,created_at,updated_at,model,reasoning_effort,cli_version,archived',
        'thread_spawn_edges': 'child_thread_id,parent_thread_id,status',
    },
    'thread_history': {'thread_turns': TURN_COLUMNS},
}


def executable(p):
    return p.is_file() and os.access(p, os.X_OK)


def desktop(app=APP):
    try:
        info = plistlib.loads((app/'Info.plist').read_bytes())
        return (isinstance(info, dict) and info.get('CFBundleIdentifier') == 'com.openai.codex'
                and info.get('CFBundleExecutable') == 'ChatGPT' and executable(app/'MacOS/ChatGPT'))
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False


def diagnostic(app=APP):
    """Recognize candidate transports without launching the CLI. Receipts confirm capture."""
    if not desktop(app) or not all(executable(app/p) for p in (CLI, 'Resources/codex-cli/bin/codex')):
        return False
    try:
        with (app/CLI).open('rb') as fp, mmap.mmap(fp.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return (data.find(b'analytics-default-enabled') >= 0 and
                    any(data.find(k) >= 0 for k in (b'tungstenite::protocol', b'codex_api::sse::responses')))
    except (OSError, ValueError, OverflowError):
        return False


def database(home, kind):
    # Never silently fall back to stale data from a pre-migration database.
    candidates = []
    for file in home.glob(kind + '_*.sqlite'):
        number = file.stem[len(kind)+1:]
        if number.isascii() and number.isdigit() and len(number) <= 10:
            candidates.append((int(number), file))
    if not candidates:
        raise sqlite3.OperationalError('No local ' + kind + ' database')
    file = max(candidates)[1]
    if file.is_symlink() or not file.is_file():
        raise sqlite3.OperationalError('Unexpected database path')
    return file


def check_schema(home):
    for kind, tables in SCHEMA.items():
        file = database(home, kind)
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro', uri=True, timeout=.15)) as c:
            c.execute('pragma trusted_schema=off')
            for table, fields in tables.items():
                columns = {r[1] for r in c.execute('pragma table_info('+table+')')}
                if not set(fields.split(',')) <= columns:
                    raise sqlite3.OperationalError('Unsupported schema: ' + table)
