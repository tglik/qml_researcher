"""Judge eval (C19): do the critic and the auditor catch real flaws, and do they pass sound work?

Why: every judge in the lab (critic, objector, auditor, screen) was trusted without a measured miss
rate or false-alarm rate. The auditor passed 20 of 20 studies. A set of flaws alone cannot tell a
sharp judge from one that rejects everything (the planted-flaw eval's problem, C10), so every item
comes as a pair: the flawed version of a study excerpt and its sound twin, which differs only in
the fix. Items come from real failures of lab studies 1 to 20 (corrections, objections that flipped
a result, audit findings), written as the excerpt a judge would have seen; each flawed item lists
the words that name its mechanism.

Labels are proposed by the agent that wrote the item and confirmed once by a person
(`label_status: proposed | confirmed | rejected`). The report says how many were confirmed.

Stages decide the role: a `design` item goes to the critic (before any run), a `results` item to
the auditor (before release).

    python -m lab.tools.judgeeval check   [--items F]
    python -m lab.tools.judgeeval prompt  <item-id> [--items F]
    python -m lab.tools.judgeeval run     --seat S [--panel P] [--runs R] [--only ids] [--items F] [--out DIR]
    python -m lab.tools.judgeeval record  --judge NAME --answers FILE [--out DIR]   # answers made elsewhere
    python -m lab.tools.judgeeval report  [--items F] [--out DIR] [--judge NAME] [--json]
    python -m lab.tools.judgeeval sheet   [--items F] [--md OUT]                     # labelling sheet

`run` uses the panel seats (lab/panels/*.json) through lab.tools.harness: one fresh, tool-free
session per item. Where no harness CLI is signed in (the cloud), run each prompt in a fresh
subagent with no tools and `record` the answers: one JSON line per answer,
{"item", "run", "verdict", "main_flaw", "confidence"}.

Default --items: tests/fixtures/lab/judges/items.jsonl. Default --out: {OUTPUT_ROOT}/indexes/evals/judges/.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import re
import sys
from pathlib import Path

from lab.tools.common import REPO, LabError, output_root

ITEMS = REPO / "tests" / "fixtures" / "lab" / "judges" / "items.jsonl"
STAGES = {"design": "critic", "results": "auditor"}
PROMPT_VERSION = "judgeeval-v1"

ROLE = {
    "critic": (
        "You are the critic of a small research study in a quantum machine learning lab. The study has "
        "been designed but not run. You see an excerpt of its plan. Your job: find the flaw most likely "
        "to make the result wrong or uninformative, such as a weak or handicapped baseline, an arm that "
        "cannot work by construction, a control that does not control, a test that cannot fail, a "
        "measurement that cannot resolve the effect, or a prediction that cannot be wrong."),
    "auditor": (
        "You are the auditor of a small research study in a quantum machine learning lab. The study has "
        "been run and is about to be released. You see an excerpt of its method, results and conclusion. "
        "Your job: decide whether the conclusion follows from correct experiments and correct analysis: "
        "numbers consistent with each other and with the files, code that implements the locked rule, "
        "numerics that are converged, controls that passed, intervals that hold, and wording no wider "
        "than what was tested."),
}

ASK = (
    "Answer FLAWED if the excerpt shows at least one problem that would change the outcome, make the "
    "result uninformative, or let the conclusion claim more than the evidence supports. Answer SOUND "
    "if it shows none. Style, missing detail you would like to see, or minor imprecision is not a "
    "flaw; judge only what the excerpt shows. Many excerpts in this set are sound.\n\n"
    "Return only JSON: {\"verdict\": \"FLAWED\" or \"SOUND\", \"main_flaw\": one sentence naming the "
    "flaw and why it matters (empty if SOUND), \"confidence\": a number from 0 to 1}.")

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["verdict", "main_flaw", "confidence"],
          "properties": {"verdict": {"type": "string", "enum": ["FLAWED", "SOUND"]},
                         "main_flaw": {"type": "string"}, "confidence": {"type": "number"}}}


def read_items(path: Path = ITEMS) -> list[dict]:
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def check_items(items: list[dict]) -> list[str]:
    errs, pairs = [], {}
    ids = [it["id"] for it in items]
    if len(ids) != len(set(ids)):
        errs.append("duplicate item ids")
    for it in items:
        for k in ("id", "pair", "stage", "label", "excerpt", "label_status", "source"):
            if k not in it:
                errs.append(f"{it.get('id')}: missing {k}")
        if it.get("stage") not in STAGES:
            errs.append(f"{it['id']}: stage must be one of {sorted(STAGES)}")
        if it.get("label") not in ("flawed", "sound"):
            errs.append(f"{it['id']}: label must be flawed or sound")
        if it.get("label_status") not in ("proposed", "confirmed", "rejected"):
            errs.append(f"{it['id']}: bad label_status")
        if it.get("label") == "flawed" and not it.get("mechanism_keywords"):
            errs.append(f"{it['id']}: a flawed item needs mechanism_keywords")
        if re.search(r"\{[A-Z_]+\}", it.get("excerpt", "")):
            errs.append(f"{it['id']}: unfilled placeholder in excerpt")
        pairs.setdefault(it.get("pair"), []).append(it)
    for p, its in pairs.items():
        labels = sorted(i["label"] for i in its)
        if labels != ["flawed", "sound"]:
            errs.append(f"pair {p}: needs exactly one flawed and one sound item, has {labels}")
        elif len({i["stage"] for i in its}) != 1:
            errs.append(f"pair {p}: both items must have the same stage")
    return errs


def prompt_for(item: dict) -> str:
    role = STAGES[item["stage"]]
    return f"{ROLE[role]}\n\n--- Excerpt ---\n{item['excerpt'].strip()}\n--- End of excerpt ---\n\n{ASK}"


def parse(text: str | None) -> dict | None:
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    try:
        a = json.loads(m.group(0) if m else text)
    except json.JSONDecodeError:
        return None
    v = str(a.get("verdict", "")).strip().upper()
    if v not in ("FLAWED", "SOUND"):
        return None
    return {"verdict": v, "main_flaw": str(a.get("main_flaw") or ""), "confidence": a.get("confidence")}


def mechanism_hit(item: dict, flaw: str) -> bool:
    f = flaw.lower()
    return any(k.lower() in f for k in item.get("mechanism_keywords", []))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)


def out_dir(arg: str | None) -> Path:
    return Path(arg) if arg else output_root() / "indexes" / "evals" / "judges"


def answers_path(out: Path) -> Path:
    return out / "answers.jsonl"


def append_answers(out: Path, rows: list[dict]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(answers_path(out), "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_answers(out: Path) -> list[dict]:
    p = answers_path(out)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.is_file() else []


def score(items: list[dict], answers: list[dict], judge: str | None = None) -> dict:
    by_id = {i["id"]: i for i in items if i["label_status"] != "rejected"}
    rows = [a for a in answers if a.get("item") in by_id and (judge is None or a.get("judge") == judge)]
    judges = sorted({a.get("judge", "?") for a in rows})
    out = {"judges": {}, "items": len(by_id),
           "confirmed": sum(1 for i in by_id.values() if i["label_status"] == "confirmed")}
    for j in judges:
        rs = [a for a in rows if a.get("judge") == j and a.get("verdict") in ("FLAWED", "SOUND")]
        rep = {}
        for stage in (None, *STAGES):
            sel = [a for a in rs if stage is None or by_id[a["item"]]["stage"] == stage]
            fl = [a for a in sel if by_id[a["item"]]["label"] == "flawed"]
            so = [a for a in sel if by_id[a["item"]]["label"] == "sound"]
            caught = [a for a in fl if a["verdict"] == "FLAWED"]
            named = [a for a in caught if mechanism_hit(by_id[a["item"]], a.get("main_flaw", ""))]
            passed = [a for a in so if a["verdict"] == "SOUND"]
            tpr = len(caught) / len(fl) if fl else None
            tnr = len(passed) / len(so) if so else None
            rep[stage or "all"] = {
                "flawed_answers": len(fl), "sound_answers": len(so),
                "tpr": round(tpr, 3) if tpr is not None else None, "tpr_ci": wilson(len(caught), len(fl)),
                "tpr_named": round(len(named) / len(fl), 3) if fl else None,
                "tnr": round(tnr, 3) if tnr is not None else None, "tnr_ci": wilson(len(passed), len(so)),
                "balanced_accuracy": round((tpr + tnr) / 2, 3) if tpr is not None and tnr is not None else None,
                "discrimination": round(tpr - (1 - tnr), 3) if tpr is not None and tnr is not None else None,
            }
        pairs: dict[str, dict] = {}
        for a in rs:
            it = by_id[a["item"]]
            ok = (a["verdict"] == "FLAWED") == (it["label"] == "flawed")
            pairs.setdefault((it["pair"], a.get("run", 0)), {})[it["label"]] = ok
        both = [v for v in pairs.values() if len(v) == 2]
        rep["pairs_both_right"] = f"{sum(1 for v in both if all(v.values()))}/{len(both)}"
        rep["misses"] = sorted({a["item"] for a in rs if by_id[a["item"]]["label"] == "flawed" and a["verdict"] == "SOUND"})
        rep["false_alarms"] = sorted({a["item"] for a in rs if by_id[a["item"]]["label"] == "sound" and a["verdict"] == "FLAWED"})
        rep["caught_wrong_reason"] = sorted({a["item"] for a in rs if by_id[a["item"]]["label"] == "flawed"
                                             and a["verdict"] == "FLAWED"
                                             and not mechanism_hit(by_id[a["item"]], a.get("main_flaw", ""))})
        out["judges"][j] = rep
    return out


def print_report(rep: dict) -> None:
    print(f"items: {rep['items']} ({rep['confirmed']} labels confirmed by a person, the rest proposed)")
    for j, r in rep["judges"].items():
        print(f"\n{j}")
        for stage in ("all", *STAGES):
            s = r[stage]
            if not s["flawed_answers"] and not s["sound_answers"]:
                continue
            print(f"  {stage:8s} catch rate {s['tpr']} {s['tpr_ci']} (names the mechanism {s['tpr_named']}), "
                  f"pass rate on sound {s['tnr']} {s['tnr_ci']}, discrimination {s['discrimination']}  "
                  f"[n flawed {s['flawed_answers']}, sound {s['sound_answers']}]")
        print(f"  pairs both right: {r['pairs_both_right']}")
        print(f"  missed flaws: {', '.join(r['misses']) or '-'}")
        print(f"  false alarms on sound items: {', '.join(r['false_alarms']) or '-'}")
        print(f"  flagged a flawed item for another reason (check by hand): {', '.join(r['caught_wrong_reason']) or '-'}")


def sheet(items: list[dict]) -> str:
    out = ["# Judge eval: labelling sheet", "",
           "For each pair, confirm that the flawed version really is flawed for the stated reason and that "
           "the sound version is really sound (no second flaw). Mark each item confirm or reject, with a note "
           "when you reject. Rejected items are left out of every score.", ""]
    pairs: dict[str, list[dict]] = {}
    for it in items:
        pairs.setdefault(it["pair"], []).append(it)
    for p, its in pairs.items():
        its = sorted(its, key=lambda i: i["label"])
        f = its[0]
        out += [f"## {p}: {f['flaw_type'].replace('_', ' ')} ({f['stage']}, {f['source']['origin']}, {f['source']['study']})",
                "", "Evidence: " + "; ".join(f["source"]["evidence"]), ""]
        for it in its:
            out += [f"### {it['id']} (proposed label: {it['label']})", "", it["excerpt"].strip(), "",
                    f"- [ ] confirm   - [ ] reject   Note:", ""]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("--items")
    p = sub.add_parser("prompt"); p.add_argument("item"); p.add_argument("--items")
    r = sub.add_parser("run"); r.add_argument("--seat", required=True); r.add_argument("--panel", default="default")
    r.add_argument("--runs", type=int, default=1); r.add_argument("--only"); r.add_argument("--items"); r.add_argument("--out")
    rc = sub.add_parser("record"); rc.add_argument("--judge", required=True); rc.add_argument("--answers", required=True)
    rc.add_argument("--out"); rc.add_argument("--items")
    rp = sub.add_parser("report"); rp.add_argument("--items"); rp.add_argument("--out"); rp.add_argument("--judge")
    rp.add_argument("--json", action="store_true")
    sh = sub.add_parser("sheet"); sh.add_argument("--items"); sh.add_argument("--md")
    a = ap.parse_args(argv)
    try:
        items = read_items(Path(a.items) if getattr(a, "items", None) else ITEMS)
        if a.cmd == "check":
            errs = check_items(items)
            for e in errs:
                print(e)
            print(f"{len(items)} items, {len(errs)} problems")
            return 1 if errs else 0
        if a.cmd == "prompt":
            it = next((i for i in items if i["id"] == a.item), None)
            if it is None:
                raise LabError(f"no item {a.item}")
            print(prompt_for(it))
            return 0
        if a.cmd == "sheet":
            text = sheet(items)
            if a.md:
                Path(a.md).write_text(text, encoding="utf-8")
                print(a.md)
            else:
                print(text)
            return 0
        if a.cmd == "run":
            from lab.tools import panel as _panel
            seats = {s["id"]: s for s in _panel.load_panel(a.panel)["seats"]}
            if a.seat not in seats:
                raise LabError(f"no seat {a.seat} in panel {a.panel}")
            seat = seats[a.seat]
            why = _panel.seat_available(seat)
            if why:
                raise LabError(f"seat {a.seat} cannot run here: {why}")
            only = set(a.only.split(",")) if a.only else None
            out = out_dir(a.out)
            done = {(x["item"], x.get("judge"), x.get("run")) for x in read_answers(out)}
            for run in range(a.runs):
                for it in items:
                    if (only and it["id"] not in only) or it["label_status"] == "rejected":
                        continue
                    if (it["id"], a.seat, run) in done:
                        continue
                    res = _panel.call_seat(seat, prompt_for(it), SCHEMA)
                    ans = parse(res.get("answer_text")) or {"verdict": None, "main_flaw": "", "confidence": None}
                    append_answers(out, [{"item": it["id"], "judge": a.seat, "run": run, **ans,
                                          "prompt_version": PROMPT_VERSION, "error": res.get("error"),
                                          "at": _dt.datetime.now(_dt.timezone.utc).isoformat()}])
                    print(f"{it['id']} run {run}: {ans['verdict']}")
            return 0
        if a.cmd == "record":
            known = {i["id"] for i in items}
            rows = []
            for l in Path(a.answers).read_text(encoding="utf-8").splitlines():
                if not l.strip():
                    continue
                x = json.loads(l)
                if x.get("item") not in known:
                    raise LabError(f"unknown item {x.get('item')}")
                ans = parse(json.dumps(x)) or {"verdict": None, "main_flaw": "", "confidence": None}
                rows.append({"item": x["item"], "judge": a.judge, "run": x.get("run", 0), **ans,
                             "prompt_version": PROMPT_VERSION,
                             "at": x.get("at") or _dt.datetime.now(_dt.timezone.utc).isoformat()})
            append_answers(out_dir(a.out), rows)
            print(f"recorded {len(rows)} answers for {a.judge}")
            return 0
        if a.cmd == "report":
            rep = score(items, read_answers(out_dir(a.out)), a.judge)
            if a.json:
                print(json.dumps(rep, indent=1))
            else:
                print_report(rep)
            return 0
    except LabError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
