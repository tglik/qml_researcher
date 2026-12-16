#!/usr/bin/env python3
"""Trace capture hook: keep a readable record of what every agent did, next to the lab's artifacts.

Registered for UserPromptSubmit, PostToolUse, PostToolUseFailure, SubagentStart, SubagentStop,
Stop and SessionEnd. Two layers, because cloud sessions do not always keep a transcript file:

  1. Event log (always). Each event is appended as one JSON line to
     `{output_root}/workspace/traces/sessions/<session_id>.jsonl`: the prompt, every tool call with
     its input and result (long fields truncated), which agent made it (`agent_id`, `agent_type`;
     empty for the main session), and each agent's final message.
  2. Full transcripts (when the files exist). On Stop / SessionEnd the main transcript, and on
     SubagentStop the subagent's own transcript, are copied gzipped to
     `{output_root}/workspace/traces/sessions/<session_id>/{main,agent-<id>}.jsonl.gz`. These carry
     the assistant's text and thinking between tool calls.

A study is linked to its sessions by the study ids (`s-YYYYMMDD-NNN`) that appear in the tool calls;
`python -m lab.tools.traces render <sid>` builds the reading page. Nothing is written when no
qml_artifacts workspace is found. Stdlib only; the hook never blocks and always exits 0.
"""
from __future__ import annotations

import datetime as _dt
import gzip
import json
import os
import re
import shutil
import sys
from pathlib import Path

MAX_FIELD = 20_000          # characters kept per string field
SECRET = re.compile(r"(sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|"
                    r"xox[abposr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})")
KEEP = ("session_id", "hook_event_name", "agent_id", "agent_type", "tool_name", "tool_use_id",
        "tool_input", "tool_response", "error", "prompt", "last_assistant_message", "duration_ms",
        "cwd", "reason", "transcript_path", "agent_transcript_path")


def output_root(event: dict) -> Path | None:
    """LAB_OUTPUT_ROOT when set (and only it); else the first candidate that holds a workspace/."""
    if os.environ.get("LAB_OUTPUT_ROOT"):
        p = Path(os.environ["LAB_OUTPUT_ROOT"]).expanduser()
        return p if (p / "workspace").is_dir() else None
    cands = [os.environ.get("CLAUDE_PLUGIN_OPTION_OUTPUT_ROOT")]
    repo = Path(__file__).resolve().parents[1]
    try:
        cands.append(json.loads((repo / "config" / "workspace.json").read_text(encoding="utf-8"))["output_root"])
    except (OSError, ValueError, KeyError):
        pass
    for base in (os.environ.get("CLAUDE_PROJECT_DIR"), event.get("cwd"), str(repo)):
        if base:
            cands += [base, str(Path(base).parent / "qml_artifacts")]
    for c in cands:
        if c and (Path(c).expanduser() / "workspace").is_dir():
            return Path(c).expanduser()
    return None


def clip(v, limit: int = MAX_FIELD):
    if isinstance(v, str):
        v = SECRET.sub("[redacted]", v)
        return v if len(v) <= limit else v[:limit] + f"\n... [truncated {len(v) - limit} chars]"
    if isinstance(v, dict):
        return {k: clip(x, limit) for k, x in v.items()}
    if isinstance(v, list):
        return [clip(x, limit) for x in v[:200]]
    return v


def copy_gz(src: str | None, dst: Path) -> str | None:
    if not src:
        return None
    p = Path(src).expanduser()
    if not p.is_file():
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    with open(p, "rb") as fi, gzip.open(tmp, "wb") as fo:
        shutil.copyfileobj(fi, fo)
    os.replace(tmp, dst)
    return str(dst)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    sid = str(event.get("session_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", sid):
        return 0
    root = output_root(event)
    if root is None:
        return 0
    sessions = root / "workspace" / "traces" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    rec = {"at": _dt.datetime.now(_dt.timezone.utc).isoformat()}
    rec.update({k: clip(event[k]) for k in KEEP if k in event})
    name = event.get("hook_event_name", "")
    if name in ("Stop", "SessionEnd"):
        rec["copied"] = copy_gz(event.get("transcript_path"), sessions / sid / "main.jsonl.gz")
    elif name == "SubagentStop":
        aid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(event.get("agent_id") or "unknown"))[:64]
        rec["copied"] = copy_gz(event.get("agent_transcript_path"), sessions / sid / f"agent-{aid}.jsonl.gz")
    line = json.dumps(rec, ensure_ascii=False)
    with open(sessions / f"{sid}.jsonl", "a", encoding="utf-8") as f:
        f.write(line + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # a capture hook must never break a session
        print(f"trace_capture hook: {e}", file=sys.stderr)
        sys.exit(0)
