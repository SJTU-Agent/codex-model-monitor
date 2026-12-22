"""Receive-only trace parsing. No process launch, proxy, or outbound traffic.

The matcher, frame regexes and JSON scanner below are extracted from
darkdarkcocoa/codex-routing-detector @ 250b0917, MIT. See licenses/.
The enclosing source/line checks are specific to our desktop observer.
"""
import json
import re
from typing import List, Optional, Tuple

RECEIVED_RE = re.compile(r"tungstenite::protocol: Received message (\{.*)$")
SENDING_RE = re.compile(r"tungstenite::protocol: Sending frame")

def models_match(requested: str, served: Optional[str]) -> Tuple[bool, Optional[str]]:
    """(match, note). A dated snapshot of the requested model counts as a match."""
    if not served:
        return False, None
    r, s = requested.strip().lower(), served.strip().lower()
    if r == s:
        return True, None
    if re.fullmatch(re.escape(r) + r"-\d{4}-\d{2}-\d{2}", s):  # exactly `<requested>-YYYY-MM-DD`
        return True, f"served a dated snapshot of {requested}: {served}"
    return False, None


def _unambiguous(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("ambiguous trace object")
    return obj


_DECODER = json.JSONDecoder(object_pairs_hook=_unambiguous)


def _decode_prefix(text: str) -> Optional[object]:
    """Only permit the terminal's reset code after a frame, not another payload."""
    try:
        obj, end = _DECODER.raw_decode(text)
        if text[end:].strip() not in ("", "\x1b[0m"):
            return None
        return obj
    except ValueError:
        return None


def parse_trace_frames(text: str) -> Tuple[List[dict], int, int]:
    """Return (received JSON frames in order, count of 'Sending frame' lines, unparsed count).

    Splits on '\\n' only: JSON strings may legally contain U+2028/U+2029/U+0085, which
    str.splitlines() would treat as line breaks.
    """
    frames: List[dict] = []
    sent = unparsed = 0
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if SENDING_RE.search(line):
            sent += 1
            continue
        m = RECEIVED_RE.search(line)
        if not m:
            continue
        obj = _decode_prefix(m.group(1))
        if isinstance(obj, dict):
            frames.append(obj)
        else:
            unparsed += 1
    return frames, sent, unparsed


WS = "tungstenite::protocol"
SSE = "codex_api::sse::responses"
_PLAIN = re.compile(r"^(?:[0-9T:.\-+]+Z?\s+TRACE\s+)?"
                    r"(tungstenite::protocol|codex_api::sse::responses): (.*)$")


def read_message(target, msg):
    """Only a typed inbound trace. Never search arbitrary text for a JSON object."""
    if not isinstance(msg, str) or "\n" in msg or "\r" in msg:
        return
    if target == WS and msg.startswith("Received message {"):
        frames, _, bad = parse_trace_frames(WS + ": " + msg)
        if len(frames) == 1 and not bad:
            return "WS", frames[0]
    elif target == SSE and msg.startswith("SSE event: {"):
        obj = _DECODER.decode(msg[len("SSE event: "):])
        if isinstance(obj, dict):
            return "SSE", obj


def decode(line, target=None):
    """Accept structured tracing output, or an anchored upstream trace line.
    When reading the local log table the target column is mandatory and authoritative.
    """
    if isinstance(line, bytes):
        line = line.decode("utf-8")
    line = line.rstrip("\r\n")
    if line.startswith("{"):
        event = _DECODER.decode(line)
        if target and event.get("target") != target:
            return
        fields = event.get("fields")
        if isinstance(fields, dict):
            return read_message(event.get("target"), fields.get("message"))
        return
    m = _PLAIN.fullmatch(line)
    if m:
        if target and m[1] != target:
            return
        return read_message(m[1], m[2])
    if target:
        return read_message(target, line)
