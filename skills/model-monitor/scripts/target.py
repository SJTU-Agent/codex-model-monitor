"""Compute the private, loopback-only panel target for open_in_codex."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

folder = Path.home() / ".codex" / "model-guard" / "inside"
config = folder / "private.json"
if config.is_symlink() or config.stat().st_mode & 0o077 or config.stat().st_uid != os.getuid():
    sys.exit("Check private panel configuration permissions.")
data = json.loads(config.read_bytes())
key = data["key"]
port = data["port"]
if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", key) or type(port) != int or not 1024 < port < 65536:
    sys.exit("Check local panel settings.")
thread = os.environ.get("CODEX_THREAD_ID", "")
if not thread:
    sys.exit("No Codex thread context.")
tag = hashlib.blake2s(thread.encode(),key=key.encode()[:32],digest_size=10).hexdigest()
query = "" if thread == data.get("thread") else "?t=" + tag
print(f"http://127.0.0.1:{port}/{query}#{key}")
