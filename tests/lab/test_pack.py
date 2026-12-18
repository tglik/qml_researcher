"""The domain-pack seam (lab.tools.pack): the QML pack reproduces the pre-split behaviour exactly,
and another pack changes the backlog vocabulary, the explainer lint and the panel context.

    python -m unittest tests.lab.test_pack -v      (from the repo root)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "domains" / "example"

# The values hard-coded in backlog.py and panel.py before the split (qml_researcher 8a5a24f).
LEGACY = {
    "REGIONS": ("classical-data", "quantum-native", "other"),
    "RUNGS": {1: "sharp negative / dequantization", 2: "quantum-inspired classical method",
              3: "measured mechanism", 4: "small-scale separation on quantum-native data",
              5: "crossover resource estimate", 6: "advantage on real data and hardware"},
    "BETS": {1: "kill-test", 2: "quantum-inspired", 3: "mechanism-probe", 4: "advantage-bet",
             5: "resource-estimate", 6: "advantage-bet"},
    "QUANTUM_CASE": ("none", "weak", "plausible", "strong"),
    "POTENTIAL": ("mechanism", "band", "window", "ensemble", "work", "output", "baseline"),
    "BET_RUNGS": (4, 6),
    "CAND_HEADINGS": ["In plain words", "Background", "The real motivation", "Why quantum, honestly",
                      "Why it might fail", "What we learn either way", "Cost and feasibility", "Sources"],
    "DIR_HEADINGS": ["In plain words", "Background", "The real motivation", "Why quantum, honestly",
                     "The case against", "If it works", "Why now", "What closes it", "Sources"],
}
LEGACY_LAB_CONTEXT = (
    "The lab is a three-person quantum machine learning startup. Its goal is a chain of small, "
    "publishable steps toward a quantum algorithm it owns, eventually with an advantage on real "
    "data or hardware. Refuting or reproducing other people's work can be publishable but is not "
    "a step toward the lab's own algorithm. The lab simulates on classical hardware now and has a "
    "neutral-atom hardware partnership.")


def py(code: str, env: dict) -> str:
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return r.stdout


class PackTest(unittest.TestCase):
    def setUp(self):
        self.vault = Path(tempfile.mkdtemp())
        self.env = {k: v for k, v in os.environ.items() if k != "LAB_PACK"}
        self.env.update({"LAB_OUTPUT_ROOT": str(self.vault), "PYTHONPATH": str(REPO)})

    def tearDown(self):
        shutil.rmtree(self.vault)

    def test_default_pack_is_qml_and_matches_the_pre_split_constants(self):
        out = py("import json; from lab.tools import backlog as b, panel as p\n"
                 "print(json.dumps({k: (getattr(b, k) if not isinstance(getattr(b, k), dict) else "
                 "{str(i): v for i, v in getattr(b, k).items()}) for k in %r} | "
                 "{'id': b.PACK['id'], 'ctx': p.LAB_CONTEXT, 'rubric': str(p.RUBRICS)}))" % list(LEGACY),
                 self.env)
        got = json.loads(out)
        self.assertEqual(got["id"], "qml")
        for k, v in LEGACY.items():
            want = {str(i): x for i, x in v.items()} if isinstance(v, dict) else list(v)
            self.assertEqual(got[k], want, k)
        self.assertEqual(got["ctx"], LEGACY_LAB_CONTEXT)
        self.assertTrue(got["rubric"].endswith("domains/qml/rubrics"))

    def test_pack_in_output_root_wins_over_the_default(self):
        shutil.copytree(EXAMPLE, self.vault / "pack")
        out = py("from lab.tools import backlog as b; print(b.PACK['id'], b.CASE_FIELD, b.RUNGS[1], b.REGIONS[0])",
                 self.env)
        self.assertEqual(out.split()[:3], ["example", "novelty_case", "counterexample"])
        self.assertIn("synthetic", out)

    def test_lab_pack_env_wins_over_output_root(self):
        shutil.copytree(EXAMPLE, self.vault / "pack")
        env = {**self.env, "LAB_PACK": str(REPO / "domains" / "qml")}
        self.assertEqual(py("from lab.tools import pack; print(pack.load()['id'])", env).strip(), "qml")

    def test_explainer_lint_uses_the_pack_case_field_and_caps(self):
        env = {**self.env, "LAB_PACK": str(EXAMPLE)}

        def bl(*args, ok=True):
            r = subprocess.run([sys.executable, "-m", "lab.tools.backlog", *args], cwd=REPO, env=env,
                               capture_output=True, text=True)
            if ok and r.returncode:
                self.fail(r.stderr)
            return r.stdout + r.stderr

        bl("direction", "add", "--id", "mix", "--title", "Online mixtures", "--thesis",
           "Mixture models fit faster online", "--target-rung", "4", "--close-criteria",
           "Close after two null studies against tuned online EM baselines")
        cid = bl("add", "--title", "Rank-aware MFA", "--claim",
                 "A rank-aware update reaches the held-out likelihood target faster than tuned online EM",
                 "--source", "A", "--base", "arXiv:2612.11252", "--direction", "mix",
                 "--region", "synthetic").strip().splitlines()[-1]
        self.assertIn("region must be one of", bl("add", "--title", "t2", "--claim",
                      "Another testable claim about mixtures with enough words here", "--source", "A",
                      "--base", "b", "--region", "quantum-native", ok=False))
        bl("score", cid, "--gate", "value", "--rung", "1", "--p", "0.5", "--note", "a negative")
        heads = json.load(open(EXAMPLE / "pack.json"))["explainer_headings"]["candidate"]
        body = "\n\n".join(f"## {h}\n\n" + "word " * 70 for h in heads)
        page = (f"---\nid: {cid}\nkind: candidate\nbet: negative\nnovelty_case: strong\n"
                f"check_status: draft\nconfidence: plausible\ntagline: t\nsources: []\n---\n{body}\n")
        p = self.vault / "indexes" / "backlog" / "explainers" / "candidates" / f"{cid}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(page, encoding="utf-8")
        out = bl("validate", "--explainers", ok=False)
        self.assertIn("novelty_case strong on a negative", out)
        self.assertNotIn("quantum_case", out)
        self.assertNotIn("headings", out)

    def test_check_rejects_a_broken_pack_and_brief_explains_a_foreign_one(self):
        bad = json.load(open(EXAMPLE / "pack.json"))
        bad["case"]["low_bets"] = ["no-such-bet"]
        (self.vault / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "lab.tools.pack", "check", str(self.vault / "bad.json")],
                           cwd=REPO, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("bet kinds", r.stderr)
        qml = subprocess.run([sys.executable, "-m", "lab.tools.pack", "brief", "explainer"], cwd=REPO,
                             env=self.env, capture_output=True, text=True).stdout
        self.assertIn("apply as written", qml)
        ex = subprocess.run([sys.executable, "-m", "lab.tools.pack", "brief", "screen-analyst"], cwd=REPO,
                            env={**self.env, "LAB_PACK": str(EXAMPLE)}, capture_output=True, text=True).stdout
        self.assertIn("novelty_case", ex)
        self.assertIn("Overlay for screen-analyst", ex)

    def test_expected_pack_guard_refuses_the_wrong_lab_before_writing(self):
        env = {**self.env, "LAB_EXPECT_PACK": "example"}       # vault has no pack -> resolves to qml
        r = subprocess.run([sys.executable, "-m", "lab.tools.backlog", "direction", "list"], cwd=REPO, env=env,
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("LAB_EXPECT_PACK=example", r.stderr)
        r = subprocess.run([sys.executable, "-m", "lab.tools.workspace", "next"], cwd=REPO, env=env,
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nothing was written", r.stderr)
        self.assertFalse((self.vault / "indexes").exists())
        shutil.copytree(EXAMPLE, self.vault / "pack")
        out = py("from lab.tools import backlog as b; print(b.PACK['id'])", env)
        self.assertEqual(out.strip(), "example")

    def test_every_shipped_pack_validates(self):
        for p in sorted((REPO / "domains").glob("*/pack.json")):
            r = subprocess.run([sys.executable, "-m", "lab.tools.pack", "check", str(p)], cwd=REPO,
                               env=self.env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{p}: {r.stderr}")


if __name__ == "__main__":
    unittest.main()
