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
assert len(json.load(open("raw.json"))["rows"]) == 2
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
        self.assertEqual(study_outcome({"null"}), "null")
        self.assertEqual(study_outcome({"supported", "invalid"}), "mixed")
        self.assertEqual(study_outcome({"refuted", "supported"}), "mixed")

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
        plan["claims"]["primary"].update(rule="Equivalence within 0.1",
            decision=dict(test="equivalence", margin=0.1, bounds=[-3, 3], alpha=0.05))
        (d / "plan.json").write_text(json.dumps(plan))
        self.run_stage(sid, "pilot")
        self.ws("amend", sid, "--by", "author-a", "--reason", "predeclare margin")
        self.prepare(sid, d, "supported", "supported")
        row = json.loads((d / "ledger.jsonl").read_text())
        self.assertEqual(row["interval"], [-3, 3])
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
        p["claims"]["fixture"] = dict(c, kind="identity", seeds={"evaluation": [3]}, min_events=0)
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
        self.prepare(sid, d, "inconclusive", "inconclusive")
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
