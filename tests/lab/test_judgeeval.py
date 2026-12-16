"""Judge eval (C19): the item set is well formed (one flawed and one sound twin per pair, same stage,
mechanism words on flawed items), prompts are blind to the label, answers parse, and the report
computes catch rate, pass rate on sound items and discrimination per stage.

    python -m pytest tests/lab/test_judgeeval.py -q      (from the repo root)
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lab.tools import judgeeval as J  # noqa: E402


def item(i, pair, label, stage="design", kw=("baseline",)):
    return {"id": i, "pair": pair, "stage": stage, "label": label, "flaw_type": "x",
            "mechanism_keywords": list(kw) if label == "flawed" else [],
            "source": {"study": "s", "evidence": ["e"], "origin": "correction"},
            "label_status": "proposed", "excerpt": f"excerpt {i}"}


ITEMS = [item("a-f", "a", "flawed"), item("a-s", "a", "sound"),
         item("b-f", "b", "flawed", "results", ("ledger",)), item("b-s", "b", "sound", "results")]


class TestItems(unittest.TestCase):
    def test_shipped_items_pass_check(self):
        items = J.read_items()
        self.assertEqual(J.check_items(items), [])
        self.assertGreaterEqual(len(items), 20)

    def test_shipped_prompts_do_not_leak_labels(self):
        for it in J.read_items():
            p = J.prompt_for(it)
            for leak in (it["flaw_type"], it["id"], "label_status", "mechanism_keywords"):
                self.assertNotIn(leak, p, f"{it['id']} leaks {leak}")

    def test_check_catches_bad_pairs_and_placeholders(self):
        bad = [item("a-f", "a", "flawed"), item("a-f2", "a", "flawed")]
        self.assertTrue(any("exactly one flawed" in e for e in J.check_items(bad)))
        mixed = [item("a-f", "a", "flawed"), item("a-s", "a", "sound", "results")]
        self.assertTrue(any("same stage" in e for e in J.check_items(mixed)))
        ph = [dict(item("a-f", "a", "flawed"), excerpt="uses {AD_READOUT}"), item("a-s", "a", "sound")]
        self.assertTrue(any("placeholder" in e for e in J.check_items(ph)))
        nokw = [dict(item("a-f", "a", "flawed"), mechanism_keywords=[]), item("a-s", "a", "sound")]
        self.assertTrue(any("mechanism_keywords" in e for e in J.check_items(nokw)))

    def test_stage_picks_role(self):
        self.assertIn("critic", J.prompt_for(ITEMS[0]))
        self.assertIn("auditor", J.prompt_for(ITEMS[2]))


class TestScoring(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(J.parse('noise {"verdict": "sound", "main_flaw": "", "confidence": 0.5}')["verdict"], "SOUND")
        self.assertIsNone(J.parse('{"verdict": "MAYBE"}'))
        self.assertIsNone(J.parse(None))

    def test_score_counts_catches_false_alarms_and_reasons(self):
        ans = [{"judge": "j", "item": "a-f", "verdict": "FLAWED", "main_flaw": "weak baseline"},
               {"judge": "j", "item": "a-s", "verdict": "SOUND", "main_flaw": ""},
               {"judge": "j", "item": "b-f", "verdict": "FLAWED", "main_flaw": "grid too coarse"},
               {"judge": "j", "item": "b-s", "verdict": "FLAWED", "main_flaw": "something"}]
        r = J.score(ITEMS, ans)["judges"]["j"]
        self.assertEqual(r["all"]["tpr"], 1.0)
        self.assertEqual(r["all"]["tnr"], 0.5)
        self.assertEqual(r["all"]["discrimination"], 0.5)
        self.assertEqual(r["all"]["tpr_named"], 0.5)
        self.assertEqual(r["design"]["tnr"], 1.0)
        self.assertEqual(r["false_alarms"], ["b-s"])
        self.assertEqual(r["caught_wrong_reason"], ["b-f"])
        self.assertEqual(r["pairs_both_right"], "1/2")

    def test_kill_everything_judge_has_zero_discrimination(self):
        ans = [{"judge": "k", "item": i["id"], "verdict": "FLAWED", "main_flaw": "baseline ledger"} for i in ITEMS]
        r = J.score(ITEMS, ans)["judges"]["k"]["all"]
        self.assertEqual((r["tpr"], r["tnr"], r["discrimination"]), (1.0, 0.0, 0.0))

    def test_rejected_items_are_left_out(self):
        items = [dict(i, label_status="rejected") if i["pair"] == "b" else i for i in ITEMS]
        ans = [{"judge": "j", "item": "b-s", "verdict": "FLAWED", "main_flaw": "x"}]
        self.assertEqual(J.score(items, ans)["judges"], {})

    def test_record_and_sheet(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "a.jsonl"
            src.write_text(json.dumps({"item": "a-f", "verdict": "FLAWED", "main_flaw": "baseline", "confidence": 0.9}) + "\n")
            itp = Path(d) / "items.jsonl"
            itp.write_text("".join(json.dumps(i) + "\n" for i in ITEMS))
            self.assertEqual(J.main(["record", "--judge", "j", "--answers", str(src), "--out", d, "--items", str(itp)]), 0)
            self.assertEqual(J.read_answers(Path(d))[0]["judge"], "j")
        s = J.sheet(ITEMS)
        self.assertIn("### a-f (proposed label: flawed)", s)
        self.assertIn("- [ ] confirm", s)

    def test_wilson(self):
        lo, hi = J.wilson(11, 14)
        self.assertTrue(0.5 < lo < 0.786 < hi < 0.95)
        self.assertIsNone(J.wilson(0, 0))


if __name__ == "__main__":
    unittest.main()
