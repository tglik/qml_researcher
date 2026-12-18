"""Study workspace (C16): lab.tools.workspace rules and the lab guard's workspace rules.

    python -m unittest tests.lab.test_workspace -v      (from the repo root)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOOK = REPO / "hooks" / "lab_guard.py"
CID = "c-20990101-001"


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        bl = self.root / "indexes" / "backlog"
        (bl / "bet_sheets").mkdir(parents=True)
        (bl / "candidates.jsonl").write_text(json.dumps({
            "id": CID, "title": "Toy bet", "claim": "A toy quantum method beats a toy baseline",
            "base": "none", "direction": "toy-direction", "stage": "gated", "history": [],
            "gate": {"novelty": {"score": 0.9}, "value": {"rung": 3, "p": 0.4}}}) + "\n")
        (bl / "bet_sheets" / f"{CID}.json").write_text(json.dumps(
            {"fatal_test": "Compute the toy bound; kill below 2x", "fatal_test_days": 2}))
        (self.root / "workspace").mkdir()
        (self.root / "workspace" / "lab.json").write_text(json.dumps(
            {"agenda": [CID], "budget": {"max_hours": 6, "max_usd": 20}}))
        self.env = {**os.environ, "LAB_OUTPUT_ROOT": str(self.root)}

    def tearDown(self):
        self.tmp.cleanup()

    def ws(self, *args, ok=True):
        r = subprocess.run([sys.executable, "-m", "lab.tools.workspace", *args], cwd=REPO, env=self.env,
                           capture_output=True, text=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        else:
            self.assertNotEqual(r.returncode, 0, r.stdout)
        return r.stdout.strip() + r.stderr.strip()

    def hook(self, tool, tin):
        r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(
            {"tool_name": tool, "tool_input": tin, "cwd": str(self.root)}), capture_output=True, text=True,
            env={k: v for k, v in os.environ.items() if k != "LAB_GUARD_OFF"})
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout.strip() else None

    def fill(self, d: Path):
        t = (d / "STUDY.md").read_text()
        for h, body in (("## Prediction", "Ratio 3.0 at 4 atoms."), ("## Disproof", "Ratio below 2."),
                        ("## Plan", "Compute both bounds; baseline tuned on 50 trials.")):
            head, rest = t.split(h, 1)
            rest = rest.split("\n## ", 1)
            t = head + h + "\n" + body + "\n" + ("\n## " + rest[1] if len(rest) > 1 else "")
        (d / "STUDY.md").write_text(t)

        plan = json.loads((d / "plan.json").read_text())
        plan.update(pilot=[0], validation=[1], evaluation=[2, 3], settings={"rank": 4})
        plan["claims"]["primary"].update(endpoint="gain", rule="below 2 refutes", unit="points",
                                         control="reference", reference=3,
                                         decision={"test": "finite", "threshold": 2})
        (d / "plan.json").write_text(json.dumps(plan))
        driver = """import json
cfg = json.load(open("config.json"))
def gain(value, control):
    return value - control
rows = [{"seed": i, "primary": {"value": i, "control": 1, "signal": i, "events": [i >= 0]}} for i in cfg["seeds"]]
fixtures = {"primary": {"actual": gain(4, 1), "broken": gain(4, 0)}}
json.dump(dict(config=cfg, rows=rows, fixtures=fixtures),
          open("outputs/result.json", "w"))
"""
        for stage in ("pilot", "evaluate"):
            (d / f"code/{stage}.py").write_text(driver)
        (d / "audit/check.py").write_text("""import json
rows = json.load(open("raw.json"))["rows"]
mean = sum(r["primary"]["value"] - r["primary"]["control"] for r in rows) / len(rows)
counts = [int(r["primary"]["signal"] >= 0) for r in sorted(rows, key=lambda r: r["seed"])]
json.dump(dict(values={"primary":mean}, references={"primary":sum([4, -1])},
               events={"primary":counts}), open("outputs/result.json","w"))
""")

    def run_stage(self, sid, stage, ok=True):
        actor = "auditor-d" if stage in ("replay", "check") else "author-a"
        return self.ws("run", sid, stage, "--by", actor, ok=ok)

    def objection(self, sid, ok=True, actor="objector-c"):
        return self.ws("objection", sid, "--script", "objections/test.py", "--by", actor, ok=ok)

    def release(self, sid, ok=False, outcome="refuted"):
        return self.ws("release", sid, "--by", "author-a", "--outcome", outcome, ok=ok)

    def prepare(self, sid, d, status="refuted", outcome="refuted"):
        rid = self.run_stage(sid, "evaluate")
        (d / "objections/test.py").write_text("""import json
rows = json.load(open("raw.json"))["rows"]
assert sorted(r["seed"] for r in rows) == sorted(json.load(open("config.json"))["seeds"])
assert all("control" in r["primary"] for r in rows)
json.dump(dict(effect="upholds", claim="primary", reason="paired control present"),
          open("outputs/result.json","w"))
""")
        self.objection(sid)
        self.run_stage(sid, "replay")
        self.run_stage(sid, "check")
        (d / "claims.json").write_text(json.dumps(dict(run=rid, outcome=outcome,
            claims={"primary": dict(status=status, reason="paired gain below 2")})))
        (d / "RESULT.md").write_text("Primary gain 1.5.")
        return rid

    def audit(self, sid, d):
        digest = self.ws("review", sid)
        (d / "AUDIT.md").write_text(
            f"---\nstudy: {sid}\nauditor: auditor-d\nverdict: PASS\nevidence_sha256: {digest}\n---\nverified\n")

    def start(self) -> tuple[str, Path]:
        self.assertEqual(self.ws("next"), CID)
        sid = self.ws("new", "--from", CID, "--by", "author-a")
        d = self.root / "workspace" / "studies" / sid
        self.assertIn("cheapest fatal test", (d / "STUDY.md").read_text())
        self.assertNotIn("rung", (d / "STUDY.md").read_text())          # no scores copied in
        return sid, d

    def lock(self, sid, d):
        self.fill(d)
        self.lock_filled(sid)

    def lock_filled(self, sid):
        self.ws("post", "announce", "--study", sid, "--by", "author-a", "--body", "Plan: compute bounds.")
        self.ws("post", "critique", "--study", sid, "--by", "critic-b", "--body", "Tune the baseline harder.")
        self.ws("post", "response", "--study", sid, "--by", "author-a", "--changed", "yes", "--body", "Done.")
        self.run_stage(sid, "pilot")
        self.ws("lock", sid, "--by", "author-a")

    def test_full_lifecycle_and_report(self):
        sid, d = self.start()
        self.lock(sid, d)
        rid = self.prepare(sid, d)
        row = json.loads((d / "ledger.jsonl").read_text())
        self.assertEqual((row["value"], row["run"], row["n"]), (1.5, rid, 2))
        self.assertIn("AUDIT.md", self.release(sid))
        self.audit(sid, d)
        self.release(sid, ok=True)
        self.ws("verify", sid)
        self.assertIn("Primary gain 1.5.", self.ws("read", "--study", sid, "--kind", "result"))
        self.run_stage(sid, "evaluate", ok=False)
        self.ws("post", "learning", "--study", sid, "--by", "author-a", "--body", "The bound is local.")
        self.ws("post", "idea", "--study", sid, "--by", "author-a", "--body", "Try control.")
        self.ws("post", "announce", "--study", sid, "--by", "author-a", "--body", "x", ok=False)
        rep = json.loads(self.ws("report"))
        self.assertEqual(rep["summary"]["released"], 1)
        self.assertEqual(rep["summary"]["design_changed_by_critique"], 1)
        self.assertEqual(rep["summary"]["outcomes"]["refuted"], 1)
        self.assertEqual(self.ws("next"), "agenda done: every candidate on lab.json has a study")
        self.assertEqual(self.hook("Write", {"file_path": str(d / "outputs" / "m.json"), "content": "x"}), "deny")

    def test_lock_needs_announce_peer_critique_and_response(self):
        sid, d = self.start()
        self.fill(d)
        self.ws("lock", sid, "--by", "author-a", ok=False)
        self.ws("post", "critique", "--study", sid, "--by", "critic-b", "--body", "x", ok=False)   # not announced
        self.ws("post", "announce", "--study", sid, "--by", "author-a", "--body", "plan")
        self.ws("post", "critique", "--study", sid, "--by", "author-a", "--body", "self", ok=False)  # self-critique
        self.ws("post", "critique", "--study", sid, "--by", "critic-b", "--body", "flaw")
        self.ws("lock", sid, "--by", "author-a", ok=False)                    # no response yet
        self.ws("post", "response", "--study", sid, "--by", "author-a", "--body", "ok", ok=False)  # needs --changed
        self.ws("post", "response", "--study", sid, "--by", "author-a", "--changed", "no", "--body", "ok")
        self.run_stage(sid, "pilot")
        self.ws("lock", sid, "--by", "author-a")

    def test_template_sections_block_lock(self):
        sid, d = self.start()
        self.ws("post", "announce", "--study", sid, "--by", "author-a", "--body", "plan")
        self.ws("post", "critique", "--study", sid, "--by", "critic-b", "--body", "flaw")
        self.ws("post", "response", "--study", sid, "--by", "author-a", "--changed", "no", "--body", "ok")
        self.assertIn("template", self.ws("lock", sid, "--by", "author-a", ok=False))

    def test_plan_frozen_after_lock_unless_corrected_and_amended(self):
        sid, d = self.start()
        self.lock(sid, d)
        study = str(d / "STUDY.md")
        self.assertEqual(self.hook("Edit", {"file_path": study}), "deny")
        (d / "STUDY.md").write_text((d / "STUDY.md").read_text() + "\nsneaky\n")   # bypassing the hook
        self.ws("release", sid, "--by", "author-a", ok=False)                 # tool also catches it
        self.ws("amend", sid, "--by", "author-a", "--reason", "x", ok=False)  # no correction posted
        self.ws("post", "correction", "--study", sid, "--by", "author-a", "--body", "baseline was wrong")
        self.assertIsNone(self.hook("Edit", {"file_path": study}))
        self.assertIn("stale", self.ws("amend", sid, "--by", "author-a", "--reason", "fix", ok=False))
        self.run_stage(sid, "pilot")
        self.ws("amend", sid, "--by", "author-a", "--reason", "fix baseline")
        self.assertEqual(self.hook("Edit", {"file_path": study}), "deny")     # amended: frozen again

    def test_bad_objections_and_audits_cannot_release(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d)
        self.assertIn("independent", self.objection(sid, ok=False, actor="author-a"))
        self.audit(sid, d)
        audit = d / "AUDIT.md"
        valid = audit.read_text()
        for old, new in [(sid, "other-study"), ("auditor-d", "author-a"), ("PASS", "FAIL")]:
            audit.write_text(valid.replace(old, new))
            self.assertIn("audit", self.release(sid))
        audit.write_text(valid)
        script = d / "objections/test.py"
        script.write_text("raise RuntimeError('never completed')")
        self.assertIn("stale objection", self.release(sid))
        self.assertIn("exited", self.objection(sid, ok=False))
        self.assertIn("stale objection", self.release(sid))

    def test_wrong_ledger_and_post_audit_edits(self):
        sid, d = self.start()
        self.lock(sid, d)
        rid = self.prepare(sid, d)
        self.audit(sid, d)
        path = d / "ledger.jsonl"
        original = path.read_text()
        path.write_text(json.dumps(dict(json.loads(original), value=99)))
        self.assertIn("recomputed", self.release(sid))
        path.write_text(original)
        for file, reason in [("RESULT.md", "stale audit"), ("code/evaluate.py", "source"),
                             ("audit/check.py", "source"), ("plan.json", "plan changed"),
                             (f"runs/{rid}/outputs/result.json", "files changed")]:
            path = d / file
            original = path.read_text()
            path.write_text(original + "\n")
            self.assertIn(reason, self.release(sid))
            path.write_text(original)
        (d / "RESULT.md").unlink()
        self.assertIn("RESULT.md", self.release(sid))
        self.ws("post", "result", "--study", sid, "--by", "author-a", "--body", "unreviewed", ok=False)

    def test_dead_pilot_and_negative_control(self):
        sid, d = self.start()
        self.fill(d)
        script = d / "code/pilot.py"
        original = script.read_text()
        for a, b, msg in [('"events": [i >= 0]', '"events": [False]', "insufficient events"),
                          ("gain(4, 0)", "gain(4, 1)", "negative control"),
                          ("gain(4, 1)", "gain(4, 2)", "known answer"),
                          ('"events": [i >= 0]', '"events": 1', "boolean trace"),
                          ("rows=rows", "rows=rows+rows", "one row"),
                          ('"control": 1', '"bad": 1', "paired control"),
                          ('"value": i', '"value": float("nan")', "nonfinite")]:
            script.write_text(original.replace(a, b))
            self.assertIn(msg, self.run_stage(sid, "pilot", ok=False))
        plan = json.loads((d / "plan.json").read_text())
        plan["evaluation"] = [0, 1]
        (d / "plan.json").write_text(json.dumps(plan))
        self.assertIn("disjoint", self.run_stage(sid, "pilot", ok=False))

    def test_inactive_evaluation_is_inconclusive(self):
        sid, d = self.start()
        self.lock(sid, d)
        script = d / "code/evaluate.py"
        script.write_text(script.read_text().replace('"signal": i, "events": [i >= 0]',
                                                     '"signal": -i, "events": [-i >= 0]'))
        self.run_stage(sid, "pilot")
        self.prepare(sid, d)
        self.assertIn("insufficient activation", self.release(sid))
        p = d / "claims.json"
        data = json.loads(p.read_text())
        data["claims"]["primary"]["status"] = "inconclusive"
        data["outcome"] = "mixed"
        p.write_text(json.dumps(data))
        self.assertIn("outcome inconclusive", self.ws("review", sid, ok=False))
        data["outcome"] = "inconclusive"
        p.write_text(json.dumps(data))
        (d / "RESULT.md").write_text("No eligible events, contrast inconclusive.")
        self.audit(sid, d)
        self.assertIn("outcome", self.release(sid))
        self.release(sid, ok=True, outcome="inconclusive")
        (d / "RESULT.md").write_text("changed")
        self.assertIn("changed", self.ws("verify", sid, ok=False))

    def test_no_stale_files_or_unverified_retries(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d)
        checker = d / "audit/check.py"
        checker.write_text(checker.read_text().replace('":mean', '":99'))
        self.assertIn("outside locked tolerance", self.run_stage(sid, "check", ok=False))
        self.assertIn("failed or stale", self.release(sid))
        denied = self.ws("run", sid, "check", "--by", "critic-b", ok=False)
        self.assertIn("critic", denied)

    def test_failed_attempt_is_retained(self):
        sid, d = self.start()
        self.lock(sid, d)
        (d / "code/evaluate.py").write_text("print('no output')")
        self.run_stage(sid, "pilot")
        self.assertIn("result.json", self.run_stage(sid, "evaluate", ok=False))
        last = json.loads((d / "runs.jsonl").read_text().splitlines()[-1])
        self.assertFalse(last["ok"])
        self.assertEqual(last["exit_code"], 0)
        self.assertIn("failed or stale", self.release(sid))
        self.assertEqual(self.hook("Edit", {"file_path": str(d / "runs" / last["id"] / "stdout.txt")}), "deny")

    def test_success_cannot_be_replaced_by_a_better_run(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d)
        for rel in ["code/evaluate.py", "inputs/new.csv", "code", "inputs", "plan.json"]:
            self.assertEqual(self.hook("Edit", {"file_path": str(d / rel)}), "deny")
        self.assertEqual(self.hook("Bash", {"command": f"echo x > {d}/inputs/data.csv"}), "deny")
        src = d / "code/evaluate.py"
        orig = src.read_text()
        src.write_text(orig.replace('"value": i', '"value": i+2'))
        self.assertIn("already started", self.run_stage(sid, "pilot", ok=False))
        self.assertIn("source", self.run_stage(sid, "evaluate", ok=False))
        self.assertIn("source", self.ws("review", sid, ok=False))
        src.write_text(orig)
        self.assertIn("use replay", self.run_stage(sid, "evaluate", ok=False))
        self.ws("review", sid)
        # A pre-existing extra successful receipt must also fail readback.
        receipts = d / "runs.jsonl"
        first = next(r for r in receipts.read_text().splitlines() if json.loads(r)["stage"] == "evaluate")
        with receipts.open("a") as log:
            print(first, file=log)
        self.assertIn("already evaluated", self.ws("review", sid, ok=False))

    def test_retry_requires_original_inputs_even_after_crash(self):
        sid, d = self.start()
        self.lock(sid, d)
        src = d / "code/evaluate.py"
        src.write_text("import os\nif os.getenv('TOY_CRASH'): raise SystemExit(17)\n" + src.read_text())
        self.run_stage(sid, "pilot")
        self.env["TOY_CRASH"] = "1"
        self.assertIn("exited 17", self.run_stage(sid, "evaluate", ok=False))
        del self.env["TOY_CRASH"]
        path = d / "inputs/data.csv"
        self.assertEqual(self.hook("Write", {"file_path": str(path)}), "deny")
        path.write_text("new data")
        self.assertIn("source", self.run_stage(sid, "evaluate", ok=False))
        path.unlink()
        self.assertIn("already started", self.run_stage(sid, "pilot", ok=False))
        self.prepare(sid, d)
        self.audit(sid, d)
        self.release(sid, ok=True)
        self.assertEqual(len((d / "ledger.jsonl").read_text().splitlines()), 1)

    def test_independent_checks_and_contradictory_conclusion(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d, "supported", "supported")
        self.assertIn("contradicts", self.ws("review", sid, ok=False))
        checker = d / "audit/check.py"
        original = checker.read_text()
        for old, new, reason in [("sum([4, -1])", "42", "outside locked tolerance"),
                                 ('":counts', '":[0, 2]', "event counts")]:
            checker.write_text(original.replace(old, new))
            self.assertIn(reason, self.run_stage(sid, "check", ok=False))

    def test_only_supplementary_attachments_can_be_absent(self):
        sid, d = self.start()
        self.lock(sid, d)
        src = d / "code/evaluate.py"
        src.write_text(src.read_text() + "\nfrom pathlib import Path\n"
                       "a = Path('outputs/attachments')\na.mkdir()\n(a/'extra.bin').write_bytes(b'abc')\n")
        self.run_stage(sid, "pilot")
        rid = self.prepare(sid, d)
        self.audit(sid, d)
        self.release(sid, ok=True)
        out = d / "runs" / rid / "outputs"
        attachment = out / "attachments/extra.bin"
        attachment.unlink()
        self.assertIn("absent and unverified", self.ws("verify", sid))
        self.assertIn("missing", self.ws("verify", sid, "--require-attachments", ok=False))
        attachment.write_bytes(b"changed")
        self.assertIn("changed", self.ws("verify", sid, ok=False))
        attachment.write_bytes(b"abc")
        self.ws("verify", sid, "--require-attachments")
        (out / "result.json").unlink()
        self.assertIn("missing", self.ws("verify", sid, ok=False))

    def test_outcomes_without_an_informative_claim(self):
        from lab.tools.workspace import study_outcome
        for statuses in [{"invalid"}, {"inconclusive"}, {"observed"}, {"invalid", "observed"}]:
            self.assertEqual(study_outcome(statuses), "inconclusive")
        for verdict in ("supported", "refuted", "null"):
            self.assertEqual(study_outcome({verdict, "observed"}), verdict)
        self.assertEqual(study_outcome({"null"}), "null")
        self.assertEqual(study_outcome({"supported", "invalid"}), "mixed")
        self.assertEqual(study_outcome({"refuted", "supported"}), "mixed")

    def test_overturn_binds_in_both_directions_and_takes_precedence(self):
        from lab.tools.workspace import verdict_for
        from lab.tools.common import LabError
        for decision in ("supported", "refuted"):
            row = {"id": "primary", "decision": decision}
            effects = {"n": "narrows", "i": "invalidates", "o": "overturns"}
            for cited in (None, "stale", "n", "i"):
                with self.assertRaisesRegex(LabError, "current overturns"):
                    verdict_for(row, {"objection_run": cited}, effects)
            self.assertEqual(verdict_for(row, {"objection_run": "o"}, effects), "invalid")

    def test_overturned_refutation_cannot_add_a_strike(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d)
        script = d / "objections/test.py"
        script.write_text(script.read_text().replace("upholds", "overturns"))
        rid = self.objection(sid)
        path = d / "claims.json"
        report = json.loads(path.read_text())
        claim = report["claims"]["primary"]
        claim["response"] = "The measured comparison no longer answers the question."
        path.write_text(json.dumps(report))
        self.assertIn("current overturns", self.ws("review", sid, ok=False))
        claim["objection_run"] = rid
        path.write_text(json.dumps(report))
        self.assertIn("expected invalid", self.release(sid))
        claim["status"] = "invalid"
        report["outcome"] = "inconclusive"
        path.write_text(json.dumps(report))
        (d / "RESULT.md").write_text("The challenge overturned the refutation.")
        self.audit(sid, d)
        self.release(sid, ok=True, outcome="inconclusive")
        self.assertEqual(json.loads((d / "ledger.jsonl").read_text())["decision"], "refuted")
        self.assert_backlog_strikes(sid, 0, "--disposition", "close")

    def assert_backlog_strikes(self, sid, count, *args):
        root = self.root / "indexes/backlog"
        candidate = root / "candidates.jsonl"
        data = json.loads(candidate.read_text())
        data["line"] = "toy"
        candidate.write_text(json.dumps(data) + "\n")
        lines = root / "lines.json"
        lines.write_text(json.dumps([dict(id="toy", status="open", strikes=[], history=[])]))
        result = subprocess.run([sys.executable, "-m", "lab.tools.backlog", "learn", sid, *args],
                                cwd=REPO, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(lines.read_text())[0]["strikes"]), count)

    def test_exploratory_endpoint_preserves_refutation_and_strike(self):
        sid, d = self.start()
        self.fill(d)
        path = d / "plan.json"
        plan = json.loads(path.read_text())
        plan["claims"]["extra"] = dict(kind="exploratory", endpoint="diagnostic", unit="points",
                                       control="fixture", rule="report only", reduce="mean",
                                       min_events=0, atol=0, reference=3)
        path.write_text(json.dumps(plan))
        for stage in ("pilot", "evaluate"):
            driver = d / f"code/{stage}.py"
            driver.write_text(driver.read_text().replace("json.dump(dict(config=cfg", '''
for row in rows:
    row["extra"] = {"value": row["seed"], "events": []}
fixtures["extra"] = fixtures["primary"]
json.dump(dict(config=cfg'''))
        checker = d / "audit/check.py"
        checker.write_text(checker.read_text().replace(
            'values={"primary":mean}', 'values={"primary":mean, "extra":2.5}').replace(
            'references={"primary":sum([4, -1])}', 'references={"primary":3, "extra":3}').replace(
            'events={"primary":counts}', 'events={"primary":counts, "extra":[0, 0]}'))
        self.lock_filled(sid)
        self.prepare(sid, d)
        path = d / "claims.json"
        report = json.loads(path.read_text())
        report["claims"]["extra"] = dict(status="observed", reason="Descriptive only.")
        report["outcome"] = "mixed"
        path.write_text(json.dumps(report))
        self.assertIn("outcome refuted", self.ws("review", sid, ok=False))
        report["outcome"] = "refuted"
        path.write_text(json.dumps(report))
        self.ws("review", sid)
        # Even a challenged exploratory endpoint cannot change the confirmatory outcome.
        script = d / "objections/test.py"
        script.write_text(script.read_text().replace('claim="primary"', 'claim="extra"')
                          .replace("upholds", "overturns"))
        rid = self.objection(sid)
        self.assertIn("respond to objection", self.ws("review", sid, ok=False))
        report["claims"]["extra"].update(status="invalid", objection_run=rid,
                                        response="Withdraw the diagnostic.")
        path.write_text(json.dumps(report))
        self.audit(sid, d)
        self.release(sid, ok=True)
        self.assertEqual(json.loads((d / "state.json").read_text())["claims"]["extra"]["status"], "invalid")
        self.assert_backlog_strikes(sid, 1)

    def test_refutation_cannot_be_softened_by_prose(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d)
        path = d / "claims.json"
        report = json.loads(path.read_text())
        self.assertEqual(json.loads((d / "ledger.jsonl").read_text())["decision"], "refuted")
        for status in ("inconclusive", "invalid"):
            report["claims"]["primary"].update(status=status, reason="Concern about the baseline.")
            report["outcome"] = "inconclusive"
            path.write_text(json.dumps(report))
            self.assertIn("expected refuted", self.ws("review", sid, ok=False))
            self.assertIn("expected refuted", self.release(sid, outcome="inconclusive"))

    def test_override_must_cite_current_objection_on_this_claim(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d, "inconclusive", "inconclusive")
        path = d / "claims.json"
        report = json.loads(path.read_text())
        claim = report["claims"]["primary"]
        claim.update(response="Restrict the conclusion.", objection_run="unrelated")
        path.write_text(json.dumps(report))
        script = d / "objections/test.py"
        script.write_text(script.read_text().replace("upholds", "narrows"))
        rid = self.objection(sid)
        self.assertIn("cite the current narrows", self.ws("review", sid, ok=False))
        claim["objection_run"] = rid
        path.write_text(json.dumps(report))
        self.ws("review", sid)
        # Rerunning the same challenge makes the old citation stale.
        self.objection(sid)
        self.assertIn("cite the current narrows", self.ws("review", sid, ok=False))
        script.write_text(script.read_text().replace("narrows", "invalidates"))
        claim["objection_run"] = self.objection(sid)
        path.write_text(json.dumps(report))
        self.assertIn("expected invalid", self.ws("review", sid, ok=False))
        claim["status"] = "invalid"
        path.write_text(json.dumps(report))
        self.audit(sid, d)
        self.release(sid, ok=True, outcome="inconclusive")
        st = json.loads((d / "state.json").read_text())
        self.assertEqual(st["claims"]["primary"]["objection_run"], claim["objection_run"])

    def test_objection_precedence_and_scope(self):
        from lab.tools.workspace import verdict_for
        from lab.tools.common import LabError
        row = {"id": "A", "decision": "supported"}
        self.assertEqual(verdict_for(row, {}, {"up": "upholds"}), "supported")
        effects = {"n": "narrows", "i": "invalidates"}
        self.assertEqual(verdict_for(row, {"objection_run": "i"}, effects), "invalid")
        with self.assertRaisesRegex(LabError, "current invalidates"):
            verdict_for(row, {"objection_run": "n"}, effects)
        with self.assertRaisesRegex(LabError, "no qualifying"):
            verdict_for(row, {"objection_run": "i"}, {"other": "upholds"})

    def test_identity_requires_each_seed_to_match_separate_target(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.ws("post", "correction", "--study", sid, "--by", "author-a", "--body", "Test identity")
        path = d / "plan.json"
        plan = json.loads(path.read_text())
        claim = plan["claims"]["primary"]
        del claim["decision"]
        claim.update(kind="identity", rule="All values equal 2.5")
        path.write_text(json.dumps(plan))
        self.assertIn("evaluation_atol", self.ws("feasibility", sid, ok=False))
        claim.update(expected=2.5, evaluation_atol=0.01)
        path.write_text(json.dumps(plan))
        checker = d / "audit/check.py"
        checker.write_text(checker.read_text().replace(' - r["primary"]["control"]', ''))
        self.run_stage(sid, "pilot")
        self.ws("amend", sid, "--by", "author-a", "--reason", "lock evaluation target")
        self.prepare(sid, d, "supported", "supported")
        row = json.loads((d / "ledger.jsonl").read_text())
        self.assertEqual((row["value"], row["max_error"], row["decision"]), (2.5, 0.5, "refuted"))
        self.assertIn("expected refuted", self.ws("review", sid, ok=False))

    def test_feasibility_uses_assigned_seed_count_and_checks_lock(self):
        sid, d = self.start()
        self.fill(d)
        path = d / "plan.json"
        p = json.loads(path.read_text())
        c = p["claims"]["primary"]
        c.update(decision=dict(test="equivalence", margin=0.1, bounds=[-1, 1], alpha=0.05))
        p["evaluation"] = list(range(2, 740))
        p["claims"]["other"] = dict(c, decision={"test": "finite", "threshold": 1})
        c["seeds"] = {"evaluation": p["evaluation"][:-1]}
        path.write_text(json.dumps(p))
        message = self.ws("feasibility", sid, ok=False)
        self.assertIn("n=737", message)
        self.assertIn("equivalence impossible", message)
        del p["claims"]["other"]
        del c["seeds"]
        path.write_text(json.dumps(p))
        self.assertIn("n=738", self.ws("feasibility", sid))
        self.ws("post", "announce", "--study", sid, "--by", "author-a", "--body", "Test margin")
        self.ws("post", "critique", "--study", sid, "--by", "critic-b", "--body", "Check width")
        self.ws("post", "response", "--study", sid, "--by", "author-a", "--body", "Fixed", "--changed", "yes")
        p["evaluation"].pop()
        path.write_text(json.dumps(p))
        self.run_stage(sid, "pilot")
        self.assertIn("equivalence impossible", self.ws("lock", sid, "--by", "author-a", ok=False))
        self.assertFalse((d / "bundle.lock.json").exists())
        p["evaluation"].append(739)
        path.write_text(json.dumps(p))
        self.run_stage(sid, "pilot")
        self.assertIn("radius=", self.ws("lock", sid, "--by", "author-a"))
        self.ws("post", "correction", "--study", sid, "--by", "author-a", "--body", "Smaller budget")
        p["evaluation"].pop()
        path.write_text(json.dumps(p))
        self.run_stage(sid, "pilot")
        self.assertIn("equivalence impossible", self.ws("amend", sid, "--by", "author-a",
                                                        "--reason", "reduce seeds", ok=False))

    def test_preregistered_bernstein_and_clipped_intervals(self):
        from lab.tools import study_evidence as ev
        from lab.tools.common import LabError
        import math
        rule = dict(test="equivalence", method="empirical_bernstein", bounds=[-1, 1],
                    margin=0.1, alpha=0.05)
        with self.assertRaisesRegex(LabError, "two independent"):
            ev.interval_radius(rule, 1)
        n = 300
        flat = ev.decision_metrics("gain", rule, [0] * n, 0)
        noisy = ev.decision_metrics("gain", rule, [-1, 1] * (n // 2), 0)
        self.assertAlmostEqual(flat["radius"], 14 * math.log(80) / (3 * (n - 1)))
        self.assertAlmostEqual(noisy["radius"] - flat["radius"], math.sqrt(2 * math.log(80) / (n - 1)))
        self.assertEqual((flat["decision"], noisy["decision"]), ("supported", "inconclusive"))
        # A one-sided physical bound can make the clipped interval narrower.
        rule.update(bounds=[-0.05, 1], method="hoeffding")
        p = dict(claims={"gain": dict(decision=rule)}, evaluation=list(range(100)))
        self.assertGreater(ev.interval_radius(rule, 100), rule["margin"])
        ev.feasibility(p)
        rule["method"] = "typo"
        with self.assertRaisesRegex(LabError, "unknown interval method"):
            ev.validate_decision("gain", dict(kind="contrast", decision=rule))

    def test_interrupted_reservation_explains_recovery(self):
        sid, d = self.start()
        self.lock(sid, d)
        (d / "runs/evaluation-1.json").write_text("{}")
        self.assertIn("start a new study", self.run_stage(sid, "evaluate", ok=False))
        self.assertIn("start a new study", self.ws("review", sid, ok=False))

    def test_bounded_intervals_and_equivalence(self):
        from lab.tools import study_evidence as ev
        from lab.tools.common import LabError
        rule = dict(test="equivalence", bounds=[-1, 1], alpha=0.05, margin=0.2)
        def estimate(x, n):
            return ev.decision_metrics("gain", rule, [x] * n, x)
        wide = estimate(0, 10)
        self.assertEqual(wide["decision"], "inconclusive")
        self.assertLess(wide["interval"][0], -0.2)
        self.assertEqual(estimate(0, 400)["decision"], "supported")
        self.assertEqual(estimate(0.5, 400)["decision"], "refuted")
        with self.assertRaisesRegex(LabError, "outside locked bounds"):
            estimate(2, 5)
        rule.update(test="above", threshold=0)
        self.assertEqual(estimate(0.4, 400)["decision"], "supported")
        self.assertEqual(estimate(-0.4, 400)["decision"], "refuted")
        self.assertEqual(estimate(0, 400)["decision"], "inconclusive")

    def test_interval_overlapping_zero_cannot_establish_equivalence(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.ws("post", "correction", "--study", sid, "--by", "author-a", "--body", "Test equivalence")
        plan = json.loads((d / "plan.json").read_text())
        plan["claims"]["primary"].update(rule="Equivalence within 2.9",
            decision=dict(test="equivalence", margin=2.9, bounds=[-3, 3], alpha=0.05))
        plan["evaluation"] = list(range(2, 10))
        driver = d / "code/evaluate.py"
        driver.write_text(driver.read_text().replace('"value": i', '"value": 2.5'))
        (d / "plan.json").write_text(json.dumps(plan))
        self.run_stage(sid, "pilot")
        self.ws("amend", sid, "--by", "author-a", "--reason", "predeclare margin")
        self.prepare(sid, d, "supported", "supported")
        row = json.loads((d / "ledger.jsonl").read_text())
        self.assertLess(row["interval"][0], 0)
        self.assertEqual(row["interval"][1], 3)
        self.assertEqual(row["decision"], "inconclusive")
        self.assertIn("contradicts", self.ws("review", sid, ok=False))

    def test_per_claim_seeds_are_exact_and_replayed(self):
        from lab.tools import study_evidence as ev
        from lab.tools.common import LabError
        _, d = self.start()
        self.fill(d)
        path = d / "plan.json"
        p = json.loads(path.read_text())
        c = p["claims"]["primary"]
        c["seeds"] = {"evaluation": [2]}
        p["claims"]["fixture"] = dict(c, kind="identity", seeds={"evaluation": [3]}, min_events=0,
                                      expected=5, evaluation_atol=0)
        del p["claims"]["fixture"]["decision"]
        path.write_text(json.dumps(p))
        p = ev.plan(d)
        config = ev.configuration(p, "evaluate")
        self.assertEqual(config["claim_seeds"], {"primary": [2], "fixture": [3]})
        rows = [dict(seed=2, primary=dict(value=4, control=1, events=[True, False])),
                dict(seed=3, fixture=dict(value=5, events=[]))]
        result = dict(config=config, rows=rows)
        measured = ev.score(p, result, "evaluate")
        self.assertEqual(measured["primary"]["n"], 1)
        self.assertEqual(measured["fixture"]["value"], 5)
        self.assertEqual(measured["fixture"]["decision"], "supported")
        ev.compare_rows(p, result, result)
        changed = json.loads(json.dumps(result))
        changed["rows"][0]["primary"]["events"].reverse()
        with self.assertRaisesRegex(LabError, "event trace"):
            ev.compare_rows(p, result, changed)
        rows[0]["fixture"] = rows[1]["fixture"]
        with self.assertRaisesRegex(LabError, "assigned claim seeds"):
            ev.score(p, result, "evaluate")
        p["claims"]["primary"]["seeds"]["evaluation"] = [0]
        path.write_text(json.dumps(p))
        with self.assertRaisesRegex(LabError, "unique subset"):
            ev.plan(d)

    def test_narrowed_scope_is_not_silently_lost(self):
        path = self.root / "indexes/backlog/candidates.jsonl"
        c = json.loads(path.read_text())
        c["gate"]["screen"] = dict(verdict="narrowed", note="unstructured decision")
        path.write_text(json.dumps(c))
        self.assertIn("approved-claim", self.ws("new", "--from", CID, "--by", "author-a", ok=False))
        c["gate"]["screen"]["approved_claim"] = "Test accuracy using 12 paired seeds."
        path.write_text(json.dumps(c))
        sid, d = self.start()
        self.assertIn("12 paired seeds", (d / "STUDY.md").read_text())
        self.assertNotIn(c["claim"], (d / "STUDY.md").read_text())

    def test_replay_requires_each_seed_and_fresh_config(self):
        sid, d = self.start()
        self.lock(sid, d)
        script = d / "code/evaluate.py"
        original = script.read_text()
        script.write_text(original.replace("rows=rows", "rows=rows[:1]"))
        self.run_stage(sid, "pilot")
        self.assertIn("one row", self.run_stage(sid, "evaluate", ok=False))

    def test_stale_configuration(self):
        sid, d = self.start()
        self.lock(sid, d)
        script = d / "code/evaluate.py"
        script.write_text(script.read_text().replace("config=cfg", "config={}"))
        self.run_stage(sid, "pilot")
        self.assertIn("configuration", self.run_stage(sid, "evaluate", ok=False))

    def test_explicit_disposition_and_verified_learning(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.ws("post", "correction", "--study", sid, "--by", "author-a", "--body", "Test paired mean")
        path = d / "plan.json"
        plan = json.loads(path.read_text())
        plan["claims"]["primary"]["decision"] = dict(test="above", bounds=[-3, 3], threshold=2, alpha=0.05)
        path.write_text(json.dumps(plan))
        self.run_stage(sid, "pilot")
        self.assertIn("warning", self.ws("amend", sid, "--by", "author-a", "--reason", "test threshold"))
        self.prepare(sid, d, "null", "null")
        self.assertIn("expected inconclusive", self.ws("review", sid, ok=False))
        path = d / "claims.json"
        report = json.loads(path.read_text())
        report["outcome"] = report["claims"]["primary"]["status"] = "inconclusive"
        path.write_text(json.dumps(report))
        self.audit(sid, d)
        self.release(sid, ok=True, outcome="inconclusive")
        def learn(*args):
            return subprocess.run([sys.executable, "-m", "lab.tools.backlog", "learn", sid, *args],
                                  cwd=REPO, env=self.env, capture_output=True, text=True)
        self.assertIn("disposition", learn().stderr)
        result = learn("--disposition", "keep")
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads((self.root / "indexes/backlog/candidates.jsonl").read_text())
        self.assertEqual(saved["evidence"][0]["claims"]["primary"]["status"], "inconclusive")
        self.assertNotEqual(saved.get("stage"), "closed")
        (d / "claims.json").write_text("{}")
        self.assertIn("changed", learn("--disposition", "close").stderr)

    def test_replay_catches_swapped_seeds_even_with_same_average(self):
        from lab.tools import study_evidence as ev
        from lab.tools.common import LabError
        p = dict(claims={"score": dict(kind="identity", atol=0)})
        rows = [dict(seed=i, score=dict(events=[True], value=i)) for i in (1, 2)]
        swapped = [dict(seed=3-r["seed"], score=r["score"]) for r in rows]
        with self.assertRaisesRegex(LabError, "replay value changed"):
            ev.compare_rows(p, dict(rows=rows), dict(rows=swapped))

    def test_follow_up_requires_fresh_seeds_for_confirmation(self):
        sid, d = self.start()
        self.lock(sid, d)
        self.prepare(sid, d)
        self.audit(sid, d)
        self.release(sid, ok=True)
        child = self.ws("new", "--from", CID, "--by", "author-a", "--follow-up", sid)
        draft = d.parent / child
        self.fill(draft)
        self.ws("post", "announce", "--study", child, "--by", "author-a", "--body", "confirm")
        self.ws("post", "critique", "--study", child, "--by", "critic-b", "--body", "new data")
        self.ws("post", "response", "--study", child, "--by", "author-a", "--changed", "no", "--body", "same")
        self.run_stage(child, "pilot")
        self.assertIn("fresh evaluation", self.ws("lock", child, "--by", "author-a", ok=False))

    def test_hook_protects_tool_files_and_log(self):
        sid, d = self.start()
        for name in ("state.json", "ledger.jsonl", "bundle.lock.json"):
            self.assertEqual(self.hook("Write", {"file_path": str(d / name), "content": "{}"}), "deny", name)
        log = self.root / "workspace" / "log" / "x.md"
        self.assertEqual(self.hook("Write", {"file_path": str(log), "content": "fake"}), "deny")
        self.assertEqual(self.hook("Bash", {"command": f"echo hi > {log}"}), "deny")
        self.assertIsNone(self.hook("Write", {"file_path": str(d / "code" / "run.py"), "content": "x"}))
        self.assertIsNone(self.hook("Read", {"file_path": str(d / "state.json")}))

    def test_agenda_is_set_by_a_person(self):
        self.ws("new", "--from", "c-20990101-999", "--by", "author-a", ok=False)


if __name__ == "__main__":
    unittest.main()
