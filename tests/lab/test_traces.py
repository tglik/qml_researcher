"""Agent traces: the trace_capture hook, the lab guard's traces rule and lab.tools.traces.

    python -m unittest tests.lab.test_traces -v      (from the repo root)
"""
from __future__ import annotations

import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CAPTURE = REPO / "hooks" / "trace_capture.py"
GUARD = REPO / "hooks" / "lab_guard.py"
SID = "s-20990101-001"
OTHER = "s-20990101-002"
SESS = "sess-1"


class TraceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "qml_artifacts"
        study = self.root / "workspace" / "studies" / SID
        study.mkdir(parents=True)
        (study / "ledger.jsonl").write_text(json.dumps({
            "id": "beta", "value": "0.70", "command": "cd code; python analyze.py ../outputs/main",
            "at": "2999-01-01T00:00:00+00:00"}) + "\n")
        self.env = {**os.environ, "LAB_OUTPUT_ROOT": str(self.root), "PYTHONPATH": str(REPO)}
        self.sessions = self.root / "workspace" / "traces" / "sessions"

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, event: dict, env: dict | None = None):
        ev = {"session_id": SESS, "cwd": str(self.root), **event}
        r = subprocess.run([sys.executable, str(CAPTURE)], input=json.dumps(ev), capture_output=True,
                           text=True, env=env or self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def test_run_ids_distinguish_retries_without_hook_events(self):
        path = self.root / "workspace" / "studies" / SID / "ledger.jsonl"
        path.write_text("".join(json.dumps(dict(id="gain", run=r, value=1)) + "\n" for r in ["first", "second"]))
        for fmt in ("md", "html"):
            self.traces("render", SID, "--format", fmt)
            page = (self.sessions.parent / f"{SID}.{fmt}").read_text()
            self.assertIn("first", page)
            self.assertIn("second", page)

    def run_study(self):
        self.hook({"hook_event_name": "UserPromptSubmit", "prompt": f"run study {SID}"})
        self.hook({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": "t1",
                   "tool_input": {"command": f"python -m lab.tools.workspace lock {SID} --by author-{SID}"},
                   "tool_response": {"stdout": "locked"}})
        self.hook({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": "t2",
                   "tool_input": {"command": "cd /x/code && python analyze.py ../outputs/main"},
                   "tool_response": {"stdout": "beta=0.70 " + "x" * 30000}})
        self.hook({"hook_event_name": "SubagentStart", "agent_id": "ag1", "agent_type": "claude"})
        self.hook({"hook_event_name": "PostToolUse", "agent_id": "ag1", "agent_type": "claude", "tool_name": "Bash",
                   "tool_use_id": "t3", "tool_input": {"command": f"python -m lab.tools.workspace post critique "
                                                                    f"--study {SID} --by critic-{SID}"},
                   "tool_response": {"stdout": "posted", "token": "ghp_" + "A" * 30}})
        tr = Path(self.tmp.name) / "agent-ag1.jsonl"
        tr.write_text("\n".join(json.dumps(r) for r in [
            {"type": "user", "message": {"role": "user", "content": "critique the plan"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "the baseline looks untuned"},
                {"type": "tool_use", "id": "t3", "name": "Bash", "input": {"command": f"post critique {SID}"}}]}},
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t3", "content": "posted"}]}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Done."}]}},
        ]) + "\n")
        self.hook({"hook_event_name": "SubagentStop", "agent_id": "ag1", "agent_type": "claude",
                   "agent_transcript_path": str(tr), "last_assistant_message": "Done."})
        self.hook({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": "t4",
                   "tool_input": {"command": f"python -m lab.tools.workspace new --from c-1 --by author-{OTHER}"},
                   "tool_response": {"stdout": OTHER}})
        self.hook({"hook_event_name": "Stop", "transcript_path": str(Path(self.tmp.name) / "missing.jsonl"),
                   "last_assistant_message": "study released"})

    def traces(self, *args):
        return subprocess.run([sys.executable, "-m", "lab.tools.traces", *args], capture_output=True, text=True,
                              env=self.env, cwd=REPO, timeout=60)

    def test_capture_writes_event_log_and_transcripts(self):
        self.run_study()
        lines = [json.loads(l) for l in (self.sessions / f"{SESS}.jsonl").read_text().splitlines()]
        self.assertEqual(len(lines), 8)
        big = lines[2]["tool_response"]["stdout"]
        self.assertIn("[truncated", big)
        self.assertLess(len(big), 21000)
        self.assertNotIn("ghp_", json.dumps(lines[4]))
        self.assertTrue((self.sessions / SESS / "agent-ag1.jsonl.gz").is_file())
        self.assertFalse((self.sessions / SESS / "main.jsonl.gz").exists())   # missing file: event log only
        with gzip.open(self.sessions / SESS / "agent-ag1.jsonl.gz", "rt") as f:
            self.assertIn("untuned", f.read())

    def test_no_workspace_no_writes(self):
        empty = Path(self.tmp.name) / "elsewhere"
        empty.mkdir()
        env = {**os.environ, "LAB_OUTPUT_ROOT": str(empty), "CLAUDE_PROJECT_DIR": str(empty)}
        self.hook({"hook_event_name": "UserPromptSubmit", "prompt": "hi", "cwd": str(empty)}, env=env)
        self.assertFalse((empty / "workspace").exists())
        self.assertFalse(self.sessions.exists())         # an explicit LAB_OUTPUT_ROOT is never second-guessed

    def test_bad_input_never_fails(self):
        r = subprocess.run([sys.executable, str(CAPTURE)], input="not json", capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0)

    def test_render_study(self):
        self.run_study()
        r = self.traces("render", SID, "--format", "md")
        self.assertEqual(r.returncode, 0, r.stderr)
        md = Path(r.stdout.strip()).read_text()
        self.assertIn(f"## author-{SID}", md)
        self.assertIn(f"## critic-{SID}", md)
        self.assertIn("THINKING: the baseline looks untuned", md)      # full transcript used for the critic
        self.assertNotIn(OTHER, md)                                     # the next study's span is cut off
        self.assertIn("`beta` = 0.70 ← a0-", md)                       # ledger number linked to its call
        r = self.traces("render", SID)
        self.assertEqual(r.returncode, 0, r.stderr)
        page = Path(r.stdout.strip()).read_text()
        self.assertIn("<details>", page)
        self.assertIn(f"critic-{SID}", page)

    def test_render_without_traces(self):
        r = self.traces("render", "s-20990101-009", "--format", "md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No traces recorded", Path(r.stdout.strip()).read_text())

    def test_list_and_session(self):
        self.run_study()
        r = self.traces("list")
        self.assertIn(SID, r.stdout)
        self.assertIn(OTHER, r.stdout)
        r = self.traces("session", SESS)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_guard_denies_writes_to_traces(self):
        self.run_study()
        target = self.sessions / f"{SESS}.jsonl"
        for tool, tin in (("Write", {"file_path": str(target), "content": "x"}),
                          ("Bash", {"command": f"echo x >> {target}"})):
            ev = {"tool_name": tool, "tool_input": tin, "cwd": str(self.root), "hook_event_name": "PreToolUse"}
            r = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(ev), capture_output=True, text=True,
                               env=self.env, timeout=30)
            self.assertIn("deny", r.stdout, (tool, r.stdout, r.stderr))
        ev = {"tool_name": "Read", "tool_input": {"file_path": str(target)}, "cwd": str(self.root)}
        r = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(ev), capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertNotIn("deny", r.stdout)


if __name__ == "__main__":
    unittest.main()
