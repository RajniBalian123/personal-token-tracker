"""Collect model calls from agent session logs.

Claude Code writes one log line per content block, each repeating the same
usage for the whole message. Keep one row per message ID + request ID, or the
numbers inflate several-fold.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class Call:
    ts: datetime
    tool: str = "claude"
    source: str = ""          # log file path; never sent anywhere
    session: str = ""
    model: str = ""
    cwd: str = ""
    branch: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write_5m: int = 0
    cache_write_1h: int = 0
    cost: float | None = None  # set by the source, else by pricing
    repo: str = ""
    message_id: str = ""
    request_id: str = ""


def parse_jsonl(path: Path) -> list[Call]:
    """Parse one Claude-Code-style JSONL session log, deduplicated."""
    calls: list[Call] = []
    seen: set[tuple[str, str]] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        msg = obj.get("message", {})
        key = (msg.get("id", ""), obj.get("requestId", ""))
        if key in seen:
            continue  # same message repeated by another content block
        seen.add(key)
        usage = msg.get("usage", {})
        calls.append(Call(
            ts=datetime.fromisoformat(obj["timestamp"].replace("Z", "+00:00")),
            tool="claude",
            source=str(path),
            session=obj.get("sessionId", ""),
            model=msg.get("model", ""),
            cwd=obj.get("cwd", ""),
            branch=obj.get("branch", ""),
            input_tokens=int(usage.get("input_tokens", 0)),
            output_tokens=int(usage.get("output_tokens", 0)),
            cache_read=int(usage.get("cache_read_input_tokens", 0)),
            cache_write_5m=int(usage.get("cache_creation_input_tokens", 0)),
            message_id=msg.get("id", ""),
            request_id=obj.get("requestId", ""),
        ))
    return calls


def resolve_repo(cwd: str, mapping: dict[str, str], allowlist: set[str]) -> str:
    """Match a working directory to a repo name. Anything not on the
    allowlist is reported as (other) — no name, no branch."""
    for prefix, repo in mapping.items():
        if cwd.startswith(prefix):
            return repo if repo in allowlist else "(other)"
    return "(other)"


def collect(log_dir: Path, mapping: dict[str, str], allowlist: set[str]) -> list[Call]:
    calls: list[Call] = []
    for path in sorted(log_dir.glob("*.jsonl")):
        for call in parse_jsonl(path):
            call.repo = resolve_repo(call.cwd, mapping, allowlist)
            if call.repo == "(other)":
                call.branch = ""
            calls.append(call)
    return calls
