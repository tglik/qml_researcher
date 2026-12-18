"""Read agent traces: what each agent of a study actually did, in order.

The trace_capture hook (hooks/trace_capture.py) appends every prompt, tool call and final message
to `{output_root}/workspace/traces/sessions/<session_id>.jsonl`, and copies full transcripts, when
the runtime keeps them, to `sessions/<session_id>/{main,agent-<id>}.jsonl.gz`. This tool turns
those into pages people and agents can read.

    python -m lab.tools.traces list                       # sessions, their agents and the studies they touch
    python -m lab.tools.traces render <sid>               # workspace/traces/<sid>.html (people)
    python -m lab.tools.traces render <sid> --format md   # workspace/traces/<sid>.md (agents)
    python -m lab.tools.traces session <session_id> [--format md|html]

A study's page holds every agent that mentions the study id in a tool call or prompt. For the main
agent of a session that ran several studies, only the span from the first to the last mention is
kept. V2 ledger values show exact producer run IDs. Legacy rows use approximate command matching. Full transcripts, when present, add the text and thinking between calls.
"""
from __future__ import annotations

import argparse
import gzip
import html
import json
import re
import sys
from pathlib import Path

from lab.tools.common import LabError, output_root

SID = re.compile(r"\bs-\d{8}-\d{3}\b")
BY = re.compile(r"--by[ =]([A-Za-z0-9_.-]+)")
SHOW = 4000          # characters shown per field before folding the rest (html)
SHOW_MD = 1500       # characters of a tool result kept in the markdown page agents read


def traces_dir(root: Path | None = None) -> Path:
    return (root or output_root()) / "workspace" / "traces"


def load_session(path: Path) -> list[dict]:
    out = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        ev["_n"] = i
        out.append(ev)
    return out


def load_sessions(root: Path | None = None) -> dict[str, list[dict]]:
    d = traces_dir(root) / "sessions"
    if not d.is_dir():
        return {}
    return {p.stem: load_session(p) for p in sorted(d.glob("*.jsonl"))}


def text_of(ev: dict) -> str:
    return json.dumps({k: ev.get(k) for k in ("tool_input", "prompt", "tool_response",
                                               "last_assistant_message")}, ensure_ascii=False)


def agent_key(ev: dict) -> str:
    return ev.get("agent_id") or ""


def agent_name(events: list[dict], aid: str) -> str:
    """The lab name the agent signs with (`--by critic-s-...`), else its type, else main."""
    for ev in events:
        m = BY.search(json.dumps(ev.get("tool_input") or {}, ensure_ascii=False))
        if m:
            return m.group(1)
    for ev in events:
        if ev.get("agent_type"):
            return f"{ev['agent_type']} ({aid[:8]})" if aid else ev["agent_type"]
    return "main session" if not aid else f"subagent {aid[:8]}"


def group_by_agent(events: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for ev in events:
        groups.setdefault(agent_key(ev), []).append(ev)
    return groups


def study_slices(sid: str, sessions: dict[str, list[dict]]) -> list[tuple[str, str, list[dict]]]:
    """(session_id, agent_id, events) for every agent that touched the study."""
    out = []
    for sess, events in sessions.items():
        for aid, evs in group_by_agent(events).items():
            hits = [i for i, ev in enumerate(evs) if sid in text_of(ev)]
            if not hits:
                continue
            if aid == "":                       # the main agent may run several studies in one session
                others = [i for i, ev in enumerate(evs) if set(SID.findall(text_of(ev))) - {sid}]
                lo, hi = hits[0], hits[-1]
                if others:
                    lo = max([i + 1 for i in others if i < lo], default=0) if lo > 0 else 0
                    later = [i for i in others if i > hi]
                    hi = (later[0] - 1) if later else len(evs) - 1
                else:
                    lo, hi = 0, len(evs) - 1
                evs = evs[lo:hi + 1]
            out.append((sess, aid, evs))
    out.sort(key=lambda t: t[2][0].get("at", "") if t[2] else "")
    return out


def full_transcript(root: Path, sess: str, aid: str) -> list[dict] | None:
    p = traces_dir(root) / "sessions" / sess / ("main.jsonl.gz" if not aid else f"agent-{aid}.jsonl.gz")
    if not p.is_file():
        return None
    rows = []
    with gzip.open(p, "rt", encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def transcript_steps(rows: list[dict]) -> list[dict]:
    """Flatten transcript messages into steps: text, thinking, tool_use, tool_result, user."""
    steps = []
    for r in rows:
        if r.get("type") not in ("user", "assistant"):
            continue
        msg = r.get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            steps.append({"kind": "user" if r["type"] == "user" else "text", "text": content, "at": r.get("timestamp")})
            continue
        for b in content or []:
            t = b.get("type")
            if t == "text":
                steps.append({"kind": "user" if r["type"] == "user" else "text", "text": b.get("text", ""),
                              "at": r.get("timestamp")})
            elif t == "thinking":
                steps.append({"kind": "thinking", "text": b.get("thinking", ""), "at": r.get("timestamp")})
            elif t == "tool_use":
                steps.append({"kind": "tool_use", "tool": b.get("name"), "input": b.get("input"),
                              "id": b.get("id"), "at": r.get("timestamp")})
            elif t == "tool_result":
                c = b.get("content")
                if isinstance(c, list):
                    c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
                steps.append({"kind": "tool_result", "text": c, "id": b.get("tool_use_id"),
                              "error": b.get("is_error"), "at": r.get("timestamp")})
    return steps


def event_steps(evs: list[dict]) -> list[dict]:
    steps = []
    for ev in evs:
        name = ev.get("hook_event_name")
        if name == "UserPromptSubmit":
            steps.append({"kind": "user", "text": ev.get("prompt", ""), "at": ev.get("at")})
        elif name in ("PostToolUse", "PostToolUseFailure"):
            steps.append({"kind": "tool_use", "tool": ev.get("tool_name"), "input": ev.get("tool_input"),
                          "id": ev.get("tool_use_id"), "at": ev.get("at")})
            res = ev.get("tool_response") if name == "PostToolUse" else ev.get("error")
            steps.append({"kind": "tool_result", "text": res, "id": ev.get("tool_use_id"),
                          "error": name == "PostToolUseFailure", "at": ev.get("at")})
        elif name == "SubagentStart":
            steps.append({"kind": "note", "text": f"subagent started: {ev.get('agent_type', '')}", "at": ev.get("at")})
        elif name in ("Stop", "SubagentStop") and ev.get("last_assistant_message"):
            steps.append({"kind": "text", "text": ev["last_assistant_message"], "at": ev.get("at")})
    return steps


def command_of(inp) -> str:
    if isinstance(inp, dict):
        return inp.get("command") or ""
    return ""


def norm_cmd(cmd: str) -> str:
    """The part of a command that identifies a run: from the interpreter on, whitespace collapsed."""
    m = re.search(r"\b(python3?|bash|sh|julia|Rscript)\b.*", cmd, re.S)
    return re.sub(r"\s+", " ", (m.group(0) if m else cmd)).strip()


def link_ledger(ledger: list[dict], agents: list[dict]) -> dict[str, str]:
    """ledger id -> anchor of the last tool call that ran its command before it was recorded."""
    calls = []
    for a in agents:
        for j, s in enumerate(a["steps"]):
            if s["kind"] == "tool_use" and command_of(s.get("input")):
                calls.append((s.get("at") or "", norm_cmd(command_of(s["input"])), f"{a['anchor']}-{j}"))
    out = {}
    for e in ledger:
        if e.get("run"):
            continue  # v2 has an exact producer ID, even when the same command was retried
        want = norm_cmd(e.get("command", ""))
        if not want:
            continue
        hits = [c for c in calls if want in c[1] and (not e.get("at") or c[0] <= e["at"])]
        if hits:
            out[e["id"]] = max(hits)[2]
    return out


def build(sid: str, root: Path | None = None) -> dict:
    root = root or output_root()
    sessions = load_sessions(root)
    agents = []
    for k, (sess, aid, evs) in enumerate(study_slices(sid, sessions)):
        rows = full_transcript(root, sess, aid)
        steps = transcript_steps(rows) if rows else event_steps(evs)
        agents.append({"name": agent_name(evs, aid), "session": sess, "agent_id": aid,
                       "full": rows is not None, "steps": steps, "anchor": f"a{k}",
                       "start": evs[0].get("at") if evs else None, "end": evs[-1].get("at") if evs else None})
    study = root / "workspace" / "studies" / sid
    ledger = []
    if (study / "ledger.jsonl").is_file():
        ledger = [json.loads(l) for l in (study / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return {"sid": sid, "agents": agents, "ledger": ledger, "links": link_ledger(ledger, agents)}


# ---------------------------------------------------------------- rendering

def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict) and ("stdout" in v or "stderr" in v):      # Bash results: show the text itself
        out = _s(v.get("stdout"))
        if v.get("stderr"):
            out += ("\n" if out else "") + "STDERR: " + _s(v["stderr"])
        return out
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=1)


def _input_line(tool: str, inp) -> str:
    if isinstance(inp, dict):
        for k in ("command", "file_path", "pattern", "prompt", "description", "url", "query"):
            if inp.get(k):
                return f"{tool}: {_s(inp[k])}"
    return f"{tool}: {_s(inp)}"


def render_md(data: dict) -> str:
    out = [f"# Traces for {data['sid']}", ""]
    if not data["agents"] and not any(e.get("run") for e in data["ledger"]):
        out.append("No traces recorded for this study. Traces exist only for runs after the trace_capture hook was installed.")
        return "\n".join(out) + "\n"
    out.append("| Agent | Session | Steps | Full transcript | From | To |")
    out.append("| --- | --- | --- | --- | --- | --- |")
    for a in data["agents"]:
        out.append(f"| {a['name']} | {a['session'][:8]} | {len(a['steps'])} | {'yes' if a['full'] else 'no'} | "
                   f"{a['start'] or ''} | {a['end'] or ''} |")
    if data["ledger"]:
        out += ["", "## Ledger numbers and the calls that produced them", ""]
        for e in data["ledger"]:
            if e.get("run"):
                out.append(f"- `{e['id']}` = {e.get('value')} ← run `{e['run']}`")
                continue
            out.append(f"- `{e['id']}` = {e.get('value')} ← {data['links'].get(e['id'], 'no matching call in the traces')}")
    for a in data["agents"]:
        out += ["", f"## {a['name']} ({a['anchor']})", ""]
        for j, s in enumerate(a["steps"]):
            tag = f"[{a['anchor']}-{j}]"
            if s["kind"] == "tool_use":
                out.append(f"{tag} CALL {_input_line(s.get('tool') or '', s.get('input'))[:SHOW]}")
            elif s["kind"] == "tool_result":
                body = _s(s.get("text"))
                out.append(f"{tag} {'ERROR' if s.get('error') else 'RESULT'} ({len(body)} chars): {body[:SHOW_MD]}"
                           + (" [...]" if len(body) > SHOW_MD else ""))
            else:
                out.append(f"{tag} {s['kind'].upper()}: {_s(s.get('text'))[:SHOW * 2]}")
    return "\n".join(out) + "\n"


CSS = """body{font:14px/1.45 -apple-system,Segoe UI,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;color:#1d1d1f}
h1{font-size:22px}h2{font-size:17px;margin-top:28px;border-bottom:1px solid #ddd;padding-bottom:4px}
table{border-collapse:collapse;margin:8px 0}td,th{border:1px solid #ddd;padding:3px 8px;text-align:left;font-size:13px}
.s{margin:6px 0;padding:6px 10px;border-left:3px solid #ccc;background:#fafafa;white-space:pre-wrap;word-break:break-word}
.user{border-color:#5b8def;background:#f1f5fe}.text{border-color:#2e9e5b;background:#f2faf5}
.thinking{border-color:#b08cd8;background:#f8f4fc;color:#444}.tool_use{border-color:#888;font-family:ui-monospace,monospace;font-size:12.5px}
.tool_result{border-color:#ccc;font-family:ui-monospace,monospace;font-size:12px;color:#333}.error{border-color:#d33;background:#fdf2f2}
.note{border-color:#eee;color:#777;font-size:12px}summary{cursor:pointer;color:#555}.k{color:#888;font-size:11px;margin-right:6px}
:target{outline:2px solid #f5a623}"""


def _fold(text: str) -> str:
    t = html.escape(text)
    if len(text) <= SHOW:
        return t
    return f"{html.escape(text[:SHOW])}<details><summary>{len(text) - SHOW} more chars</summary>{html.escape(text[SHOW:])}</details>"


def render_html(data: dict) -> str:
    sid = html.escape(data["sid"])
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Traces {sid}</title><style>{CSS}</style></head><body>",
           f"<h1>Traces for {sid}</h1>"]
    if not data["agents"] and not any(e.get("run") for e in data["ledger"]):
        out.append("<p>No traces recorded for this study. Traces exist only for runs after the trace_capture hook was installed.</p>")
        return "".join(out) + "</body></html>"
    out.append("<table><tr><th>Agent</th><th>Session</th><th>Steps</th><th>Full transcript</th><th>From</th><th>To</th></tr>")
    for a in data["agents"]:
        out.append(f"<tr><td><a href='#{a['anchor']}'>{html.escape(a['name'])}</a></td><td>{html.escape(a['session'][:8])}</td>"
                   f"<td>{len(a['steps'])}</td><td>{'yes' if a['full'] else 'no: tool calls and final message only'}</td>"
                   f"<td>{html.escape(a['start'] or '')}</td><td>{html.escape(a['end'] or '')}</td></tr>")
    out.append("</table>")
    if data["ledger"]:
        out.append("<h2>Ledger numbers</h2><table><tr><th>Id</th><th>Value</th><th>Produced by</th></tr>")
        for e in data["ledger"]:
            link = data["links"].get(e["id"])
            cell = f"<a href='#{link}'>{link}</a>" if link else "no matching call in the traces"
            if e.get("run"):
                cell = "run " + html.escape(e["run"])
            out.append(f"<tr><td>{html.escape(e['id'])}</td><td>{html.escape(_s(e.get('value')))}</td><td>{cell}</td></tr>")
        out.append("</table>")
    for a in data["agents"]:
        out.append(f"<h2 id='{a['anchor']}'>{html.escape(a['name'])}</h2>")
        for j, s in enumerate(a["steps"]):
            aid = f"{a['anchor']}-{j}"
            k = s["kind"]
            cls = "error" if s.get("error") else k
            if k == "tool_use":
                body = _fold(_input_line(s.get("tool") or "", s.get("input")))
            elif k == "tool_result":
                txt = _s(s.get("text"))
                body = f"<details><summary>result, {len(txt)} chars</summary>{_fold(txt)}</details>" if len(txt) > 300 else _fold(txt)
            elif k == "thinking":
                txt = _s(s.get("text"))
                body = f"<details><summary>thinking, {len(txt)} chars</summary>{_fold(txt)}</details>"
            else:
                body = _fold(_s(s.get("text")))
            out.append(f"<div class='s {cls}' id='{aid}'><span class='k'>{aid} {html.escape(k)}</span>{body}</div>")
    return "".join(out) + "</body></html>"


def session_data(sess: str, root: Path | None = None) -> dict:
    root = root or output_root()
    path = traces_dir(root) / "sessions" / f"{sess}.jsonl"
    if not path.is_file():
        raise LabError(f"no trace for session {sess} in {path.parent}")
    agents = []
    for k, (aid, evs) in enumerate(group_by_agent(load_session(path)).items()):
        rows = full_transcript(root, sess, aid)
        agents.append({"name": agent_name(evs, aid), "session": sess, "agent_id": aid, "full": rows is not None,
                       "steps": transcript_steps(rows) if rows else event_steps(evs), "anchor": f"a{k}",
                       "start": evs[0].get("at"), "end": evs[-1].get("at")})
    return {"sid": f"session {sess}", "agents": agents, "ledger": [], "links": {}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("render"); r.add_argument("sid")
    r.add_argument("--format", choices=("html", "md"), default="html"); r.add_argument("--out")
    s = sub.add_parser("session"); s.add_argument("session_id")
    s.add_argument("--format", choices=("html", "md"), default="md"); s.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "list":
            sessions = load_sessions()
            if not sessions:
                print(f"no traces under {traces_dir() / 'sessions'}")
            for sess, evs in sessions.items():
                names = sorted({agent_name(e, k) for k, e in group_by_agent(evs).items()})
                sids = sorted({m for ev in evs for m in SID.findall(text_of(ev))})
                print(f"{sess}  {evs[0].get('at', '')[:16]} .. {evs[-1].get('at', '')[:16]}  "
                      f"{len(evs)} events  agents: {', '.join(names)}  studies: {', '.join(sids) or '-'}")
            return 0
        data = build(a.sid) if a.cmd == "render" else session_data(a.session_id)
        text = render_html(data) if a.format == "html" else render_md(data)
        name = a.sid if a.cmd == "render" else f"session-{a.session_id}"
        out = Path(a.out) if a.out else traces_dir() / f"{name}.{a.format}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(out)
        return 0
    except LabError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
