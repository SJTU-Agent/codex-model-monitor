"""Issue a short-lived local panel ticket without putting the permanent key in the URL."""
import os
from pathlib import Path
import re
import sys

base = Path.home() / ".codex" / "model-guard"
sys.path.insert(0, str(base / "hotkey"))
import route

thread = os.environ.get("CODEX_THREAD_ID", "")
if not re.fullmatch(route.UUID, thread, re.I):
    sys.exit("No local Codex thread context.")
ticket = route.make({"access": True, "title": "", "docs": ["codex://threads/" + thread]})
print(f"http://127.0.0.1:{ticket['port']}/?view=shortcut#hk.{ticket['ticket']}")
