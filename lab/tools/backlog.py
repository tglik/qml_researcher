"""Candidate backlog: directions → candidates → programs, behind one ingest gate.

Files (under {output_root}/indexes/backlog/):
    directions.json     list of direction objects (the lab's bets)
    candidates.jsonl    one candidate per line (ideas from sources A–E)

    relations.json      judged relations between directions (independence check, merge proposals)

Every source writes candidates with `add`; nothing else writes the files. The ingest gate
(`/qml-ingest`) records its checks with `score`. A human picks from `queue` and links the program.

    python -m lab.tools.backlog direction add  --id ID --title T --thesis TEXT --target-rung N
                                               --close-criteria TEXT [--share 0.2] [--cards a,b]
    python -m lab.tools.backlog direction set  ID --status open|paused|closed --reason TEXT
    python -m lab.tools.backlog direction list
    python -m lab.tools.backlog direction score ID --plausibility P --impact I --confidence low|medium|high
                                               --plausibility-note TEXT --impact-note TEXT [--by WHO]
    python -m lab.tools.backlog direction rank                # ranked directions: what to fund first
    python -m lab.tools.backlog relate A B --kind dependent|overlap|shared-tooling|independent
                                       --proposal merge|move|keep --note TEXT [--evidence c-1 c-2]
                                       [--move CID:DIRECTION ...] [--into ID] [--status proposed|accepted|rejected]
    python -m lab.tools.backlog independence                  # cross-direction signals vs recorded relations
    python -m lab.tools.backlog require CID --on CID2 --why TEXT [--drop]
    python -m lab.tools.backlog order  [--direction ID]       # recommended start order inside a direction
    python -m lab.tools.backlog decide A B --status accepted|rejected --by WHO   # a person's call on a proposal
    python -m lab.tools.backlog path   CID --off --why TEXT | --on   # step toward our own algorithm, or not
    python -m lab.tools.backlog move   CID --to ID --reason TEXT   # apply an accepted move or merge
    python -m lab.tools.backlog direction edit ID [--title T] [--thesis TEXT] [--summary S] [--payoff S] [--target T] --reason TEXT
                                    # summary: one sentence, what it is; payoff: one sentence, impact if it works
    python -m lab.tools.backlog add    --title T --claim TEXT --source A|B|C|D|E --base REF
                                       [--direction ID] [--region R] [--by WHO] [--force]
    python -m lab.tools.backlog score  CID --gate novelty|screen|value|potential ...
    python -m lab.tools.backlog lane   CID --lane step|bet --why TEXT   # override the default lane
    python -m lab.tools.backlog bet    CID --sheet FILE.json   # Heilmeier bet sheet + fatal test (C14)
    python -m lab.tools.backlog panel  RUN.jsonl               # import multi-model panel medians and spreads
    python -m lab.tools.backlog pending                      # candidates the gate has not finished
    python -m lab.tools.backlog queue  [--direction ID] [--top N]
    python -m lab.tools.backlog pick   CID --by WHO
    python -m lab.tools.backlog link   CID --thread PATH
    python -m lab.tools.backlog outcome CID --furthest STAGE [--rung N]
    python -m lab.tools.backlog report                       # yield per source, region, direction
    python -m lab.tools.backlog validate [--explainers]   # --explainers also lints explainer pages
    python -m lab.tools.backlog explain-hash ID            # claim hash an explainer records
    python -m lab.tools.backlog explain-status             # missing / stale / draft / signed explainers

Learning from released lab studies (C17): explicit rules, not a score formula.
    python -m lab.tools.backlog line add --id ID --direction D --title T --mechanism TEXT
    python -m lab.tools.backlog line tag ID CID [CID ...]        # candidates that share the mechanism
    python -m lab.tools.backlog line set ID --status open|paused --reason TEXT --by WHO
    python -m lab.tools.backlog line last-test ID --cid CID --kill TEXT --by WHO   # one reprieve
    python -m lab.tools.backlog line list
    python -m lab.tools.backlog learn SID                         # a released study's verdict → backlog
    python -m lab.tools.backlog review CID --study SID --effect kills|weakens|strengthens|none --why TEXT
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import pack as _pack
from .common import LabError, main_wrapper, now, output_root, today

# Domain-specific vocabulary comes from the active domain pack (lab/tools/pack.py, domains/README.md).
PACK = _pack.load()

SOURCES = {"A": "build-on-base", "B": "open-problem", "C": "combination-grid",
           "D": "programmatic-search", "E": "scout/algorithm/variants", "S": "lab-study"}
REGIONS = tuple(PACK["regions"])
DIRECTION_STATUS = ("open", "paused", "closed")
SCREEN = ("pass", "narrowed", "killed")
# Candidate stages, in order. `killed-*` and `duplicate` are terminal unless explored.
STAGES = ("new", "gated", "picked", "program", "closed")
FURTHEST = ("gate", "screen", "prereg", "run", "verdict", "promoted")
RUNGS = _pack.rungs(PACK)
DUP_THRESHOLD = 0.6        # word-set Jaccard on title + claim
EXPLORE_RATE = 0.10        # share of gated candidates shown regardless of score
# Advantage-potential profile (criteria/advantage_potential.md): seven upfront questions, each rated
# 0 (no) · 1 (unclear or partly) · 2 (yes), plus the kind of evidence behind the claimed speedup.
# Recorded and reported, never part of the gate decision or the rank until `report` shows it predicts.
POTENTIAL = tuple(PACK["potential"])
EVIDENCE = ("none", "conjectured", "heuristic", "stage1", "stage2")
POTENTIAL_BANDS = ((0, 4, "low 0-4"), (5, 9, "mid 5-9"), (10, 14, "high 10-14"))
# Direction score = plausibility × impact (expected impact, 0–5): what to fund first.
# plausibility: chance the direction's thesis holds at its target rung before its close criteria fire.
# impact: what the lab has if it does, on this scale.
# impact: how far the direction moves us toward an algorithm WE own (Tsahi, 2026-11-20). Refuting or
# reproducing other people's work is publishable but is not a step toward our own method.
IMPACT = {1: "no step toward an algorithm we own: refutes or reproduces other people's work",
          2: "a measured property, baseline or tool our own method needs",
          3: "a working small-scale version of our own method, or its cheapest fatal check passed",
          4: "our method beats a strong classical baseline in a named regime: a claim we own",
          5: "our method shows an advantage on a path to real data or hardware"}
SCORE_CONFIDENCE = ("low", "medium", "high")
RELATION_KINDS = ("dependent", "overlap", "shared-tooling", "independent")
PROPOSALS = ("merge", "move", "keep")
RELATION_STATUS = ("proposed", "accepted", "rejected")
EVIDENCE_REF = re.compile(r"\b(c-\d{8}-\d{3}|s-\d{8}-\d{3}|arXiv:\s?\d{4}\.\d{4,5}|experiments/\S+|exp \d+)")
MISFILE_MARGIN = 0.05
SURVEY_SPREAD = 2          # a base shared by more directions than this is a survey, not a dependency signal      # a candidate this much closer to another direction's text is flagged
STOP = set("a an the of on in for to and or with by at from is are be does do can vs versus than "
           "that this as its it into over under using via".split())


# --- storage -------------------------------------------------------------------------------
def root() -> Path:
    return output_root() / "indexes" / "backlog"


def load_directions() -> list[dict]:
    p = root() / "directions.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def save_directions(ds: list[dict]) -> None:
    root().mkdir(parents=True, exist_ok=True)
    (root() / "directions.json").write_text(json.dumps(ds, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_candidates() -> list[dict]:
    p = root() / "candidates.jsonl"
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_candidates(cs: list[dict]) -> None:
    root().mkdir(parents=True, exist_ok=True)
    (root() / "candidates.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cs), encoding="utf-8")


def load_relations() -> list[dict]:
    p = root() / "relations.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def save_relations(rs: list[dict]) -> None:
    root().mkdir(parents=True, exist_ok=True)
    (root() / "relations.json").write_text(json.dumps(rs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def get(cs: list[dict], cid: str) -> dict:
    for c in cs:
        if c["id"] == cid:
            return c
    raise LabError(f"no candidate {cid}")


# --- dedupe --------------------------------------------------------------------------------
def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


CLAIM_RE = re.compile(r"\*\*Claim, in one sentence:\*\*\s*(.+)")


def past_programs() -> list[tuple[str, str]]:
    """(thread, text) for every lab program and closed experiment, for dedupe."""
    out = []
    exp = output_root() / "experiments"
    if not exp.exists():
        return out
    for d in sorted(p for p in exp.glob("*/*") if p.is_dir()):
        parts = [d.name.replace("_", " ")]
        for name in ("HYPOTHESIS.md", "README.md", "VERDICT.md"):
            f = d / name
            if f.exists():
                text = f.read_text(encoding="utf-8", errors="replace")
                m = CLAIM_RE.search(text)
                heading = next((l.lstrip("# ").strip() for l in text.splitlines() if l.startswith("# ")), "")
                parts += [m.group(1) if m else "", heading]
                break
        out.append((f"{d.parent.name}/{d.name}", " ".join(parts)))
    return out


def find_duplicate(text: str, cs: list[dict]) -> tuple[str, float] | None:
    t = tokens(text)
    best = None
    for c in cs:
        s = jaccard(t, tokens(c["title"] + " " + c["claim"]))
        if s >= DUP_THRESHOLD and (best is None or s > best[1]):
            best = (c["id"], s)
    for thread, ptext in past_programs():
        s = jaccard(t, tokens(ptext))
        if s >= DUP_THRESHOLD and (best is None or s > best[1]):
            best = (thread, s)
    return best


def explore_flag(cid: str) -> bool:
    """Deterministic ~10% sample: shown in the queue regardless of score, to measure gate false kills."""
    return int(hashlib.sha256(cid.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < EXPLORE_RATE


# --- gate status ---------------------------------------------------------------------------
def gate_state(c: dict) -> str:
    """'pending' until novelty and screen are recorded; then 'killed' or 'passed'."""
    g = c.get("gate", {})
    nov, scr = g.get("novelty"), g.get("screen")
    if (nov and nov.get("prior_exists")) or (scr and scr.get("verdict") == "killed"):
        return "killed"
    return "passed" if nov and scr else "pending"


def potential_total(c: dict) -> int | None:
    pot = (c.get("gate") or {}).get("potential")
    return sum(pot["answers"].values()) if pot else None


def potential_band(c: dict) -> str:
    t = potential_total(c)
    return "not scored" if t is None else next(name for lo, hi, name in POTENTIAL_BANDS if lo <= t <= hi)


def potential_tag(c: dict) -> str:
    pot = (c.get("gate") or {}).get("potential")
    return f"pot {potential_total(c):>2}/14 {pot['evidence_class']:<9}" if pot else "pot  -/14          "


def rank_score(c: dict) -> float:
    g = c.get("gate", {})
    nov = (g.get("novelty") or {}).get("score", 0.5)
    val = g.get("value") or {}
    return round(val.get("rung", 1) * val.get("p", 0.1) * (0.5 + nov), 4)


# --- lanes: steps and bets (C14, 2026-11-22) ------------------------------------------------
# Strategic buckets first, rank inside a bucket second. Steps keep expected value, shown as bands;
# bets are never multiplied by p: they are ordered by sheet, champion, upside and the cost of their
# cheapest fatal test (real-options logic, X's "monkey first"). See docs/lab/components/C14_lanes.md.
LANES = ("step", "bet")
LANE_SHARE = {"step": 0.5, "bet": 0.5}      # effort split; Tsahi chose 50% bets on 2026-11-22
BET_RUNGS = tuple(PACK["bet_rungs"])                         # default lane when none is recorded
BET_P_FLOOR = 0.05                         # below this a bet is treated as ruled out, not as a long shot
STEP_BANDS = ((1.2, "A"), (0.6, "B"), (0.0, "C"))
QUICK_FATAL_DAYS = 5                       # a sheeted bet this cheap to kill starts early in its direction
HEILMEIER = ("what", "today", "new", "who_cares", "risks", "cost", "time", "exams")
HEILMEIER_Q = {"what": "What are you trying to do, with no jargon?",
               "today": "How is it done today, and what limits current practice?",
               "new": "What is new in our approach, and why do we think it will work?",
               "who_cares": "Who cares? If it works, what difference does it make?",
               "risks": "What are the risks?",
               "cost": "How much will it cost?",
               "time": "How long will it take?",
               "exams": "What are the mid-term and final exams?"}
CONFIDENCE_BAND = {"high": 0.15, "medium": 0.30, "low": 0.50}   # relative error bar on a direction score
PANEL_CRITERIA = ("no_go", "on_path", "rung", "plausibility", "upside", "insight", "fatal_test_days", "champion")


def panel(c: dict, criterion: str) -> dict | None:
    return ((c.get("gate") or {}).get("panel") or {}).get(criterion)


def effective(c: dict, key: str):
    """A number the lanes use: the panel median when the panel scored it, else the single gate agent's."""
    pv = panel(c, key)
    if pv is not None and pv.get("median") is not None:
        return pv["median"]
    g = c.get("gate") or {}
    if key == "rung":
        return (g.get("value") or {}).get("rung")
    if key == "plausibility":
        return (g.get("value") or {}).get("p")
    if key == "upside":
        return (g.get("bet") or {}).get("upside")
    if key == "fatal_test_days":
        return (g.get("bet") or {}).get("fatal_test_days")
    return None


AGENT_AUTHORS = ("agent", "claude", "screen-analyst", "panel")


def human_lane(c: dict) -> str | None:
    rec = c.get("lane") or {}
    by = str(rec.get("by") or "agent").lower()
    return rec.get("lane") if rec.get("lane") and not by.startswith(AGENT_AUTHORS) else None


def lane(c: dict) -> str:
    """'off' (not on our path); else a lane a person recorded; else the panel: 'bet' when its upside
    median is at least 4, or one judge gives 4+ and the panel is split or a judge champions it (the
    wildcard rule); else a lane an agent recorded (bet sheet); else 'bet' for rungs 4 and 6."""
    if off_path(c):
        return "off"
    if human_lane(c):
        return human_lane(c)
    up = panel(c, "upside") or {}
    if up.get("median") is not None:
        top = max([v for v in (up.get("scores") or {}).values() if isinstance(v, (int, float))] or [up["median"]])
        wild = top >= 4 and (up.get("contested") or championed(c))
        return "bet" if up["median"] >= 4 or wild else "step"
    rec = (c.get("lane") or {}).get("lane")
    if rec:
        return rec
    return "bet" if effective(c, "rung") in BET_RUNGS else "step"


def ev_score(c: dict) -> float:
    """Expected value of a step: rung × p × (0.5 + novelty), with panel medians where they exist."""
    g = c.get("gate", {})
    nov = (g.get("novelty") or {}).get("score", 0.5)
    rung, p = effective(c, "rung") or 1, effective(c, "plausibility")
    return round(rung * (0.1 if p is None else p) * (0.5 + nov), 4)


def step_band(c: dict) -> str:
    v = ev_score(c)
    return next(name for lo, name in STEP_BANDS if v >= lo)


def lottery(cid: str, seed: str = "") -> int:
    """Fixed tie-break inside a band: decimals below the band are noise, so we do not pretend to rank them."""
    return int(hashlib.sha256((seed + cid).encode()).hexdigest()[:8], 16)


def has_sheet(c: dict) -> bool:
    return bool((c.get("gate") or {}).get("bet"))


def championed(c: dict) -> bool:
    ch = panel(c, "champion") or {}
    return any((v or 0) >= 1 for v in (ch.get("scores") or {}).values()) or (ch.get("median") or 0) >= 1


def contested(c: dict) -> bool:
    """One champion, or a split panel on upside or plausibility: the wildcard rule (Villum, Volkswagen)."""
    return championed(c) or any((panel(c, k) or {}).get("contested") for k in ("upside", "plausibility"))


def no_go(c: dict) -> bool:
    return ((panel(c, "no_go") or {}).get("median") or 0) >= 0.5


def bet_open(c: dict) -> bool:
    """A bet stays in the lane unless it is closed (tested), the gate killed it, a no-go result rules it
    out, or p is below the floor."""
    p = effective(c, "plausibility")
    return (c.get("stage") != "closed" and gate_state(c) != "killed" and not no_go(c)
            and (p is None or p >= BET_P_FLOOR))


def bet_key(c: dict) -> tuple:
    days = effective(c, "fatal_test_days")
    return (not has_sheet(c), not contested(c), -(effective(c, "upside") or effective(c, "rung") or 0),
            days if days is not None else 999, c["id"])


def step_key(c: dict) -> tuple:
    return (STEP_BANDS.index(next(b for b in STEP_BANDS if b[1] == step_band(c))), lottery(c["id"]))


def quick_bet(c: dict) -> bool:
    days = effective(c, "fatal_test_days")
    return lane(c) == "bet" and has_sheet(c) and days is not None and days <= QUICK_FATAL_DAYS


def lane_rows(cs: list[dict]) -> dict[str, list[dict]]:
    """Gated, passed, on-path candidates split by lane, each lane in its own order."""
    live = [c for c in cs if c.get("stage") == "gated" and gate_state(c) == "passed"]
    bets = sorted((c for c in live if lane(c) == "bet" and bet_open(c)), key=bet_key)
    steps = sorted((c for c in live if lane(c) == "step"), key=step_key)
    return {"bet": bets, "step": steps}


def direction_interval(d: dict) -> tuple[float, float] | None:
    s = direction_score(d)
    if s is None:
        return None
    w = CONFIDENCE_BAND.get((d.get("assessment") or {}).get("confidence"), 0.5)
    return s * (1 - w), s * (1 + w)


def cheapest_bet_days(d: dict, cs: list[dict]) -> float | None:
    days = [effective(c, "fatal_test_days") for c in cs if c.get("direction") == d["id"]
            and lane(c) == "bet" and has_sheet(c) and bet_open(c)]
    days = [x for x in days if x is not None]
    return min(days) if days else None


def tie_groups(ds: list[dict], cs: list[dict]) -> list[list[dict]]:
    """Open, scored directions in groups whose error bars overlap the group leader's. Inside a group the
    cheapest decisive test goes first (a direction with no sheeted bet loses the tie), then the score."""
    scored = [d for d in ranked_directions(ds) if d.get("status") == "open" and direction_score(d) is not None]
    groups: list[list[dict]] = []
    for d in scored:
        lo_lead = direction_interval(groups[-1][0])[0] if groups else None
        if groups and direction_interval(d)[1] >= lo_lead:
            groups[-1].append(d)
        else:
            groups.append([d])
    out = []
    for g in groups:
        out.append(sorted(g, key=lambda d: (cheapest_bet_days(d, cs) is None, cheapest_bet_days(d, cs) or 0,
                                            -direction_score(d), d["id"])))
    return out


# --- portfolio: direction score, independence, candidate order -----------------------------
SENTENCE_WORDS = 35        # the table's two lines per direction: what it is, and what success buys


def lint_sentence(name: str, text: str) -> None:
    """One plain sentence for the overview row: --summary (what it is) or --payoff (impact if it works)."""
    n = len(text.split())
    if n < 8 or n > SENTENCE_WORDS:
        raise LabError(f"--{name} must be one sentence of 8-{SENTENCE_WORDS} words (got {n})")
    if len(re.findall(r"[.!?](\s|$)", text.strip())) != 1 or not text.strip().endswith((".", "!", "?")):
        raise LabError(f"--{name} must be exactly one sentence")


def direction_score(d: dict) -> float | None:
    a = d.get("assessment")
    return round(a["plausibility"] * a["impact"], 2) if a else None


def ranked_directions(ds: list[dict]) -> list[dict]:
    """Open directions first, by score; unscored and paused/closed after."""
    return sorted(ds, key=lambda d: (d.get("status") != "open", direction_score(d) is None,
                                     -(direction_score(d) or 0), d["id"]))


def requires_ids(c: dict) -> list[str]:
    return [r["id"] for r in c.get("requires") or []]


def off_path(c: dict) -> bool:
    """Marked as not a step toward the direction's own target algorithm (e.g. only refutes others' work)."""
    return bool((c.get("path") or {}).get("off"))


def startable(c: dict) -> bool:
    """Candidates that belong in a start order: not killed, not closed, on the path to our algorithm."""
    return gate_state(c) != "killed" and c.get("stage") != "closed" and not off_path(c)


def start_order(cs: list[dict], direction: str | None, ls: list[dict] | None = None) -> list[tuple[int, dict]]:
    """Recommended start order inside one direction, as (step, candidate).

    A candidate becomes available once every prerequisite inside the direction is placed (a
    requirement in another direction counts as met here; `independence` flags it). Among the
    available ones the next step is, in order of preference:
      1. one the gate has scored (unscored candidates wait for the gate);
      2. one that more candidates wait on: its result decides whether they are worth running
         (the lab's cheapest-fatal rule);
      3. a bet with a sheet whose fatal test costs QUICK_FATAL_DAYS or less ("monkey first");
      4. the rest by band (A, B, C), a fixed lottery inside a band; a bet with no sheet or a slow
         fatal test waits like a step.
    Blocked candidates (a paused line that did not name them its last test, or a study review due,
    C17) go after every unblocked one. Killed and closed candidates are left out. A requires cycle raises.
    """
    ls = load_lines() if ls is None else ls
    mine = {c["id"]: c for c in cs if c.get("direction") == direction and startable(c)}
    reqs = {cid: {r for r in requires_ids(c) if r in mine} for cid, c in mine.items()}
    dependents = Counter(r for rs_ in reqs.values() for r in rs_)
    prio = lambda cid: (blocked_reason(mine[cid], ls) is not None,
                        not (mine[cid].get("gate") or {}).get("value"), -dependents[cid],
                        not quick_bet(mine[cid]), step_key(mine[cid]), cid)
    placed: list[dict] = []
    done: set[str] = set()
    while len(placed) < len(mine):
        ready = [cid for cid in mine if cid not in done and reqs[cid] <= done]
        if not ready:
            raise LabError("requires cycle among " + ", ".join(sorted(set(mine) - done)))
        nxt = min(ready, key=prio)
        done.add(nxt)
        placed.append(mine[nxt])
    return [(i + 1, c) for i, c in enumerate(placed)]


# --- learning from studies: lines, two strikes, evidence review (C17, 2026-11-26) ----------
# A released study changes the backlog through explicit rules, never through a score formula:
#   1. the tested candidate closes with the study's verdict;
#   2. a refuted verdict is a strike on the candidate's line (a group of candidates that share one
#      mechanism); STRIKES_TO_PAUSE strikes pause the line, and at most one named last test, with its
#      kill threshold written down beforehand, may still run; a person reopens a paused line;
#   3. every open candidate in the same line, and the direction's assessment, become "review due":
#      a candidate records kills | weakens | strengthens | none with a reason (weakens and
#      strengthens need a value rescore after the study); the direction clears it by being rescored.
# No multiplier on p: refuting one mechanism says nothing about a sibling built to avoid it, and
# direction scores move inside their own error bars. Pausing a direction stays a person's call.
LINE_STATUS = ("open", "paused")
STRIKES_TO_PAUSE = 2
REVIEW_EFFECTS = ("kills", "weakens", "strengthens", "none")
STUDY_VERDICTS = ("supported", "refuted", "null", "mixed", "inconclusive")


def load_lines() -> list[dict]:
    p = root() / "lines.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def save_lines(ls: list[dict]) -> None:
    root().mkdir(parents=True, exist_ok=True)
    (root() / "lines.json").write_text(json.dumps(ls, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def get_line(ls: list[dict], lid: str) -> dict:
    for ln in ls:
        if ln["id"] == lid:
            return ln
    raise LabError(f"no line {lid}")


def blocked_reason(c: dict, ls: list[dict]) -> str | None:
    """Why a candidate may not start now: a study review is due on it, or its line is paused and it
    is not that line's named last test."""
    if c.get("review_due"):
        return f"review due after {', '.join(c['review_due'])}"
    ln = next((x for x in ls if x["id"] == c.get("line")), None)
    if ln and ln["status"] == "paused" and (ln.get("last_test") or {}).get("cid") != c["id"]:
        return f"line {ln['id']} paused"
    return None


def _ts(s: str | None) -> float:
    import datetime as _dt
    return _dt.datetime.fromisoformat(s).timestamp() if s else 0.0


def study_state(sid: str) -> dict:
    p = output_root() / "workspace" / "studies" / sid / "state.json"
    if not p.exists():
        raise LabError(f"no study {sid} at {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def cmd_line(a) -> None:
    ls, cs, ds = load_lines(), load_candidates(), load_directions()
    if a.lcmd == "add":
        if any(x["id"] == a.id for x in ls):
            raise LabError(f"line {a.id} exists")
        if a.direction not in {d["id"] for d in ds}:
            raise LabError(f"no direction {a.direction}")
        if len(a.mechanism.split()) < 8:
            raise LabError("--mechanism must state the shared assumption a refutation would hit (≥ 8 words)")
        ls.append({"id": a.id, "direction": a.direction, "title": a.title, "mechanism": a.mechanism,
                   "status": "open", "strikes": [], "last_test": None,
                   "history": [{"at": now(), "status": "open", "reason": "created", "by": a.by or "agent"}]})
        save_lines(ls)
        print(f"line {a.id} open in {a.direction}")
    elif a.lcmd == "tag":
        ln = get_line(ls, a.id)
        for cid in a.cids:
            c = get(cs, cid)
            if c.get("direction") != ln["direction"]:
                raise LabError(f"{cid} is in {c.get('direction')}, line {a.id} is in {ln['direction']}")
            c["line"] = ln["id"]
        save_candidates(cs)
        print(f"line {a.id}: tagged {', '.join(a.cids)}")
    elif a.lcmd == "set":
        ln = get_line(ls, a.id)
        if a.status not in LINE_STATUS:
            raise LabError(f"--status must be one of {LINE_STATUS}")
        ln["status"] = a.status
        if a.status == "open":
            ln["last_test"] = None
        ln["history"].append({"at": now(), "status": a.status, "reason": a.reason, "by": a.by})
        save_lines(ls)
        print(f"line {a.id} → {a.status}" + (f" ({len(ln['strikes'])} strikes stay on record; "
                                             "the next refutation pauses it again)"
                                             if a.status == "open" and len(ln["strikes"]) >= STRIKES_TO_PAUSE else ""))
    elif a.lcmd == "last-test":
        ln = get_line(ls, a.id)
        c = get(cs, a.cid)
        if c.get("line") != ln["id"] or c.get("stage") == "closed":
            raise LabError(f"{a.cid} is not an open candidate of line {a.id}")
        if ln.get("last_test"):
            raise LabError(f"line {a.id} already names {ln['last_test']['cid']} as its last test")
        if len((a.kill or "").split()) < 6:
            raise LabError("--kill must state the pre-registered number that ends the line (≥ 6 words)")
        ln["last_test"] = {"cid": a.cid, "kill": a.kill, "by": a.by, "at": now()}
        ln["history"].append({"at": now(), "status": ln["status"], "reason": f"last test {a.cid}: {a.kill}",
                              "by": a.by})
        save_lines(ls)
        print(f"line {a.id}: {a.cid} is the last test; if it fails ({a.kill}) the line stays paused")
    else:
        for ln in ls:
            mem = [c for c in cs if c.get("line") == ln["id"]]
            lt = (ln.get("last_test") or {}).get("cid") or "-"
            print(f"{ln['id']:<32} {ln['status']:<6} strikes {len(ln['strikes'])}/{STRIKES_TO_PAUSE}  "
                  f"last test {lt:<15} open {sum(c.get('stage') != 'closed' for c in mem)}/{len(mem)}  "
                  f"{ln['direction']}")


def cmd_learn(a) -> None:
    st = study_state(a.sid)
    if st.get("status") != "released":
        raise LabError(f"{a.sid} is {st.get('status')}; learn from released studies only")
    if st.get("version") == 2:
        from .workspace import verify
        verify(a.sid)
    verdict = st.get("outcome")
    if verdict not in STUDY_VERDICTS:
        raise LabError(f"{a.sid} was released without an outcome; learn needs one of {STUDY_VERDICTS}")
    cs, ds, ls = load_candidates(), load_directions(), load_lines()
    c = get(cs, st["from"])
    if any(e.get("study") == a.sid for e in c.get("evidence") or []):
        raise LabError(f"{a.sid} was already learned into {c['id']}")
    released = st.get("released") or now()
    out = [f"{a.sid} ({verdict}) → {c['id']}"]
    c.setdefault("evidence", []).append({"study": a.sid, "verdict": verdict, "role": "tested", "at": now()})
    if st.get("claims"):
        c["evidence"][-1]["claims"] = st["claims"]
        c["evidence"][-1]["scope"] = st["scope"]
        if verdict in ("mixed", "null", "inconclusive") and a.disposition is None:
            raise LabError("mixed/null/inconclusive evidence needs --disposition keep|close")
        if a.disposition == "keep":
            if verdict not in ("mixed", "null", "inconclusive") or c.get("stage") == "closed":
                raise LabError("keep is for an open candidate with mixed/null/inconclusive evidence")
            c["history"].append({"at": now(), "stage": c["stage"], "study": a.sid, "verdict": verdict})
            save_candidates(cs)
            print(f"{a.sid} evidence recorded. {c['id']} stays open for a revised study.")
            return
    if c.get("stage") != "closed":
        rung = ((c.get("gate") or {}).get("value") or {}).get("rung") if verdict == "supported" else None
        c["outcome"] = {"furthest": "verdict", "rung": rung, "study": a.sid, "at": now()}
        c["stage"] = "closed"
        c["history"].append({"at": now(), "stage": "closed", "study": a.sid, "verdict": verdict})
        out.append(f"  {c['id']} closed ({verdict})")
    ln = next((x for x in ls if x["id"] == c.get("line")), None)
    if ln:
        if verdict == "refuted" and not any(s["study"] == a.sid for s in ln["strikes"]):
            ln["strikes"].append({"study": a.sid, "cid": c["id"], "at": released})
        n = len(ln["strikes"])
        if (ln.get("last_test") or {}).get("cid") == c["id"]:
            ln["last_test"] = None
            if verdict == "supported":
                ln["status"] = "open"
                reason = f"last test {c['id']} supported by {a.sid}: line reopens"
            else:
                ln["status"] = "paused"
                reason = f"last test {c['id']} {verdict} in {a.sid}: line stays paused; only a person reopens it"
            ln["history"].append({"at": now(), "status": ln["status"], "reason": reason, "by": "learn"})
            out.append(f"  line {ln['id']}: {reason}")
        elif verdict == "refuted" and n >= STRIKES_TO_PAUSE and ln["status"] == "open":
            ln["status"] = "paused"
            reason = f"{n} strikes ({', '.join(s['cid'] for s in ln['strikes'])}): paused"
            ln["history"].append({"at": now(), "status": "paused", "reason": reason, "by": "learn"})
            out.append(f"  line {ln['id']}: {reason}; name at most one last test with `line last-test`")
        else:
            out.append(f"  line {ln['id']}: {n}/{STRIKES_TO_PAUSE} strikes, {ln['status']}")
        sib = [x for x in cs if x.get("line") == ln["id"] and x["id"] != c["id"] and startable(x)
               and _ts(((x.get("gate") or {}).get("value") or {}).get("at") or x.get("added")) < _ts(released)]
        # a sibling added or value-scored after the release already saw the result
        for x in sib:
            if a.sid not in (x.get("review_due") or []):
                x.setdefault("review_due", []).append(a.sid)
        if sib:
            out.append(f"  review due on {len(sib)} sibling(s): {', '.join(x['id'] for x in sib)}")
    else:
        out.append(f"  {c['id']} has no line: no sibling is reviewed (tag one with `line tag`)")
    d = next((x for x in ds if x["id"] == c.get("direction")), None)
    if d and d.get("assessment") and _ts(d["assessment"].get("at")) < _ts(released):
        if a.sid not in (d.get("review_due") or []):
            d.setdefault("review_due", []).append(a.sid)
        out.append(f"  direction {d['id']}: review due (rescore with `direction score`, citing {a.sid})")
    elif d:
        out.append(f"  direction {d['id']}: already rescored after {a.sid}")
    save_candidates(cs)
    save_lines(ls)
    save_directions(ds)
    print("\n".join(out))


def cmd_review(a) -> None:
    cs = load_candidates()
    c = get(cs, a.cid)
    if a.link:
        st = study_state(a.study)
        source = get(cs, st["from"])
        if (st.get("status") != "released" or not c.get("line") or source.get("line") != c["line"]
                or c["id"] == source["id"] or any(e["study"] == a.study for e in c.get("evidence") or [])):
            raise LabError("link requires a released study of a distinct sibling with no existing evidence link")
        if st.get("version") == 2:
            from .workspace import verify
            verify(a.study)
        c.setdefault("review_due", []).append(a.study)
    if a.study not in (c.get("review_due") or []):
        raise LabError(f"{c['id']} has no review due for {a.study}")
    if a.effect not in REVIEW_EFFECTS:
        raise LabError(f"--effect must be one of {REVIEW_EFFECTS}")
    if len((a.why or "").split()) < 8:
        raise LabError("--why must say how the study's result bears on this claim (≥ 8 words); "
                       "for `none`, say why the claim survives it")
    released = study_state(a.study).get("released")
    if a.effect in ("weakens", "strengthens"):
        val = (c.get("gate") or {}).get("value") or {}
        if _ts(val.get("at")) <= _ts(released):
            raise LabError(f"{a.effect} needs a value rescore after {a.study} first: "
                           f"`backlog score {c['id']} --gate value --rung N --p P --note '... {a.study} ...'`")
    c["review_due"] = [s for s in c["review_due"] if s != a.study]
    if not c["review_due"]:
        del c["review_due"]
    c.setdefault("evidence", []).append({"study": a.study, "effect": a.effect, "why": a.why, "role": "sibling",
                                          "by": a.by or "agent", "at": now()})
    if a.effect == "kills":
        c["outcome"] = {"furthest": "gate", "rung": None, "study": a.study, "at": now()}
        c["stage"] = "closed"
        c["history"].append({"at": now(), "stage": "closed", "study": a.study, "effect": "kills"})
    save_candidates(cs)
    print(f"{c['id']}: {a.study} {a.effect}" + (" (closed)" if a.effect == "kills" else ""))


def direction_text(d: dict, cs: list[dict]) -> set[str]:
    words = tokens(d.get("title", "") + " " + d.get("thesis", ""))
    for c in cs:
        if c.get("direction") == d["id"]:
            words |= tokens(c["title"])
    return words


def independence_signals(ds: list[dict], cs: list[dict]) -> dict[tuple[str, str], dict]:
    """Mechanical evidence that two directions are not independent, per unordered pair.

    cross_requires  a candidate in one direction requires a candidate in the other
    misfiled        a candidate's text is closer to the other direction than to its own (leave-one-out)
    shared_base     both directions build candidates on the same base reference (surveys excluded)
    """
    by_id = {c["id"]: c for c in cs}
    out: dict[tuple[str, str], dict] = defaultdict(lambda: {"cross_requires": [], "misfiled": [], "shared_base": []})
    key = lambda a, b: tuple(sorted((a, b)))
    dids = [d["id"] for d in ds]
    for c in cs:
        for r in requires_ids(c):
            o = by_id.get(r)
            if o and o.get("direction") and c.get("direction") and o["direction"] != c["direction"]:
                out[key(c["direction"], o["direction"])]["cross_requires"].append(f"{c['id']}→{r}")
    for c in cs:
        own = c.get("direction")
        if not own:
            continue
        t = tokens(c["title"] + " " + c["claim"])
        sims = {}
        for d in ds:
            others = [x for x in cs if x is not c]
            sims[d["id"]] = jaccard(t, direction_text(d, others))
        best = max(sims, key=sims.get)
        if best != own and sims[best] - sims.get(own, 0) >= MISFILE_MARGIN:
            out[key(own, best)]["misfiled"].append(f"{c['id']}({own}→{best})")
    bases = defaultdict(set)
    for c in cs:
        if c.get("direction"):
            for ref in re.findall(r"arXiv:\s?(\d{4}\.\d{4,5})", c.get("base") or ""):
                bases[ref].add(c["direction"])
    for ref, owners in bases.items():
        if len(owners) > SURVEY_SPREAD:          # a survey or compendium every direction cites
            continue
        owners = sorted(owners)
        for i, a in enumerate(owners):
            for b in owners[i + 1:]:
                out[key(a, b)]["shared_base"].append(ref)
    return {k: v for k, v in out.items() if k[0] in dids and k[1] in dids}


def folded(d: dict, rs: list[dict], cs: list[dict]) -> str | None:
    """Why a direction would stop existing if the open proposals were accepted, else None:
    it is the absorbed side of a merge, or every one of its live candidates is proposed to move."""
    live = [r for r in rs if r.get("status") != "rejected" and d["id"] in (r["a"], r["b"])]
    mine = {c["id"] for c in cs if c.get("direction") == d["id"] and startable(c)}
    moving = mine & {m["id"] for r in live if r["proposal"] == "move" for m in r.get("moves") or []
                     if m.get("to") != d["id"]}
    into = next((r["into"] for r in live if r["proposal"] == "merge" and r.get("into") not in (None, d["id"])), None)
    if into:
        return (f"splits: {len(moving)} candidates move to other directions, the rest merges into {into}"
                if moving else f"merges into {into}")
    if mine and mine == moving:
        return "all its candidates move to other directions"
    return None


def relation_for(rs: list[dict], a: str, b: str) -> dict | None:
    k = tuple(sorted((a, b)))
    return next((r for r in rs if tuple(sorted((r["a"], r["b"]))) == k), None)


# --- commands ------------------------------------------------------------------------------
def cmd_direction(a) -> None:
    ds = load_directions()
    if a.dcmd == "add":
        if any(d["id"] == a.id for d in ds):
            raise LabError(f"direction {a.id} exists")
        if a.target_rung not in RUNGS:
            raise LabError("target rung must be 1–6")
        if len(a.close_criteria.split()) < 6:
            raise LabError("close criteria must say what result closes the direction (≥ 6 words)")
        ds.append({"id": a.id, "title": a.title, "thesis": a.thesis, "target_rung": a.target_rung,
                   "close_criteria": a.close_criteria, "share": a.share, "status": "open",
                   "hypothesis_cards": [x for x in (a.cards or "").split(",") if x],
                   "created": today(), "history": [{"at": now(), "status": "open", "reason": "created"}]})
        save_directions(ds)
        print(f"direction {a.id} open")
    elif a.dcmd == "set":
        d = next((x for x in ds if x["id"] == a.id), None)
        if not d:
            raise LabError(f"no direction {a.id}")
        if a.status not in DIRECTION_STATUS:
            raise LabError(f"status must be one of {DIRECTION_STATUS}")
        d["status"] = a.status
        d["history"].append({"at": now(), "status": a.status, "reason": a.reason})
        save_directions(ds)
        print(f"direction {a.id} → {a.status}")
        if a.status == "closed":
            print("closed: propose an exclusion-ledger entry via /qml-promote if the close criteria fired")
    elif a.dcmd == "edit":
        d = next((x for x in ds if x["id"] == a.id), None)
        if not d:
            raise LabError(f"no direction {a.id}")
        changed = {k: v for k, v in (("title", a.title), ("thesis", a.thesis), ("summary", a.summary),
                                     ("payoff", a.payoff), ("target_algorithm", a.target)) if v}
        if not changed:
            raise LabError("edit needs --title, --thesis, --summary, --payoff or --target")
        if "target_algorithm" in changed and not 6 <= len(changed["target_algorithm"].split()) <= 60:
            raise LabError("--target must name the algorithm we would own, or say 'None: …' (6-60 words)")
        for k in ("summary", "payoff"):
            if k in changed:
                lint_sentence(k, changed[k])
        d.update(changed)
        d["history"].append({"at": now(), "status": d["status"], "reason": a.reason, "edited": sorted(changed)})
        save_directions(ds)
        stale = {"title", "thesis"} & set(changed)
        print(f"direction {a.id}: edited {', '.join(sorted(changed))}" + (" (its explainer is now stale)" if stale else ""))
    elif a.dcmd == "score":
        d = next((x for x in ds if x["id"] == a.id), None)
        if not d:
            raise LabError(f"no direction {a.id}")
        if not 0 <= a.plausibility <= 1:
            raise LabError("--plausibility must be in [0, 1]: the chance the thesis holds before the close criteria fire")
        if not 1 <= a.impact <= 5:
            raise LabError("--impact must be in [1, 5]: " + "; ".join(f"{k} {v}" for k, v in IMPACT.items()))
        if a.confidence not in SCORE_CONFIDENCE:
            raise LabError(f"--confidence must be one of {SCORE_CONFIDENCE}")
        for name, note in (("plausibility", a.plausibility_note), ("impact", a.impact_note)):
            if len((note or "").split()) < 8:
                raise LabError(f"--{name}-note must give the reason (≥ 8 words)")
        if not EVIDENCE_REF.search(a.plausibility_note):
            raise LabError("--plausibility-note must cite its evidence: a candidate id, an arXiv id or an experiment")
        d["assessment"] = {"plausibility": a.plausibility, "impact": a.impact, "confidence": a.confidence,
                           "plausibility_note": a.plausibility_note, "impact_note": a.impact_note,
                           "by": a.by or "agent", "at": now()}
        cleared = d.pop("review_due", None)
        save_directions(ds)
        if cleared:
            print(f"direction {a.id}: study review cleared ({', '.join(cleared)})")
        print(f"direction {a.id}: score {direction_score(d)} = plausibility {a.plausibility} × impact {a.impact}")
    elif a.dcmd == "rank":
        cs = load_candidates()
        rs = load_relations()
        groups = tie_groups(ds, cs)
        tied = {d["id"]: gi for gi, g in enumerate(groups, 1) if len(g) > 1 for d in g}
        order = [d for g in groups for d in g] + [d for d in ranked_directions(ds) if d not in sum(groups, [])]
        for i, d in enumerate(order, 1):
            s = direction_score(d)
            ass = d.get("assessment") or {}
            mine = [c for c in cs if c.get("direction") == d["id"]]
            gated = sum(1 for c in mine if gate_state(c) != "pending")
            flags = [f"{r['proposal']} with {r['b'] if r['a'] == d['id'] else r['a']}" for r in rs
                     if d["id"] in (r["a"], r["b"]) and r["proposal"] != "keep" and r["status"] == "proposed"]
            score_s = f"{s:>4}" if s is not None else "   -"
            iv = direction_interval(d)
            bets = sum(1 for c in mine if lane(c) == "bet" and bet_open(c) and gate_state(c) == "passed")
            days = cheapest_bet_days(d, cs)
            tie = f"tie {tied[d['id']]}" if d["id"] in tied else ""
            print(f"{i:>2}. {score_s} [{iv[0]:.2f}-{iv[1]:.2f}] " if iv else f"{i:>2}. {score_s} {'':<12} ", end="")
            print(f"P {ass.get('plausibility', '-'):<4} × I {ass.get('impact', '-'):<3} "
                  f"conf {ass.get('confidence', '-'):<6} {d['status']:<6} {tie:<6} gated {gated}/{len(mine):<3} "
                  f"bets {bets} fatal {str(days) + 'd' if days is not None else '-':<5} "
                  f"{d['id']}" + (f"   [{'; '.join(flags)}]" if flags else ""))
            if d.get("review_due"):
                print(f"        review due: rescore after {', '.join(d['review_due'])} (`direction score`)")
            paused = [ln["id"] for ln in load_lines() if ln.get("direction") == d["id"] and ln["status"] == "paused"]
            if paused:
                print(f"        paused lines: {', '.join(paused)}")
            fold = folded(d, rs, cs) if d["status"] == "open" else None
            if fold:
                print(f"        not an independent direction if the proposals are accepted: {fold}")
        if tied:
            print("Tied directions overlap within their confidence bars; inside a tie the cheapest decisive "
                  "bet test goes first, and a direction with no bet sheet loses the tie.")
        unscored = [d["id"] for d in ds if not d.get("assessment")]
        if unscored:
            print(f"Not scored: {', '.join(unscored)}")
    else:
        cs = load_candidates()
        for d in ds:
            n = sum(1 for c in cs if c.get("direction") == d["id"])
            print(f"{d['id']:<32} {d['status']:<7} rung {d['target_rung']}  share {d.get('share') or '-':<5} "
                  f"candidates {n:<3} {d['title']}")


def cmd_add(a) -> None:
    if a.source not in SOURCES:
        raise LabError(f"source must be one of {list(SOURCES)}")
    if a.region and a.region not in REGIONS:
        raise LabError(f"region must be one of {REGIONS}")
    if len(a.claim.split()) < 8:
        raise LabError("claim must be a testable sentence (≥ 8 words): what, against which baseline, at what size")
    cs = load_candidates()
    if a.direction and not any(d["id"] == a.direction for d in load_directions()):
        raise LabError(f"no direction {a.direction} (create it, or omit to leave the candidate unassigned)")
    dup = find_duplicate(a.title + " " + a.claim, cs)
    if dup and not a.force:
        raise LabError(f"duplicate of {dup[0]} (similarity {dup[1]:.2f}); rephrase the step, or --force with a reason")
    n = sum(1 for c in cs if c["id"].startswith(f"c-{today().replace('-', '')}")) + 1
    cid = f"c-{today().replace('-', '')}-{n:03d}"
    c = {"id": cid, "title": a.title, "claim": a.claim, "source": a.source, "base": a.base,
         "direction": a.direction or None, "region": a.region or "other", "by": a.by or "agent",
         "added": now(), "stage": "new", "explore": explore_flag(cid), "gate": {},
         "dedupe": {"closest": dup[0], "similarity": round(dup[1], 2), "forced": True} if dup else None,
         "thread": None, "outcome": None, "history": [{"at": now(), "stage": "new"}]}
    cs.append(c)
    save_candidates(cs)
    print(cid)


def cmd_score(a) -> None:
    cs = load_candidates()
    c = get(cs, a.cid)
    g = c.setdefault("gate", {})
    if a.approved_claim and (a.gate != "screen" or a.verdict != "narrowed"):
        raise LabError("--approved-claim belongs to a narrowed screen")
    if a.gate == "novelty":
        if a.score is None or not 0 <= a.score <= 1:
            raise LabError("novelty needs --score in [0, 1]")
        if a.prior_exists and not a.evidence:
            raise LabError("--prior-exists needs --evidence (the arXiv id of the prior work)")
        g["novelty"] = {"score": a.score, "prior_exists": a.prior_exists,
                        "evidence": a.evidence or [], "note": a.note or "", "at": now()}
    elif a.gate == "screen":
        if a.verdict not in SCREEN:
            raise LabError(f"screen needs --verdict {SCREEN}")
        if a.verdict == "killed" and not a.note:
            raise LabError("a screen kill needs --note naming the mechanism and the deciding gate")
        if a.verdict == "narrowed" and not (a.approved_claim or "").strip():
            raise LabError("a narrowed screen needs --approved-claim with the full scoped claim")
        g["screen"] = {"verdict": a.verdict, "gates": a.gates or "", "note": a.note or "", "at": now()}
        if a.verdict == "narrowed":
            g["screen"]["approved_claim"] = a.approved_claim.strip()
    elif a.gate == "value":
        if a.rung not in RUNGS or a.p is None or not 0 <= a.p <= 1:
            raise LabError("value needs --rung 1–6 and --p in [0, 1]")
        g["value"] = {"rung": a.rung, "p": a.p, "note": a.note or "", "at": now()}
    elif a.gate == "potential":
        try:
            vals = [int(x) for x in (a.answers or "").split(",")]
        except ValueError:
            vals = []
        if len(vals) != len(POTENTIAL) or any(v not in (0, 1, 2) for v in vals):
            raise LabError(f"potential needs --answers with {len(POTENTIAL)} values, each 0, 1 or 2, "
                           f"in the order {','.join(POTENTIAL)}")
        if a.evidence_class not in EVIDENCE:
            raise LabError(f"potential needs --evidence-class {EVIDENCE}")
        if not a.note:
            raise LabError("potential needs --note naming the mechanism and the weakest answer")
        g["potential"] = {"answers": dict(zip(POTENTIAL, vals)), "evidence_class": a.evidence_class,
                          "note": a.note, "at": now()}
    else:
        raise LabError("gate must be novelty | screen | value | potential")
    if c["stage"] == "new" and gate_state(c) != "pending":
        c["stage"] = "gated"
        c["history"].append({"at": now(), "stage": "gated", "gate": gate_state(c)})
    save_candidates(cs)
    print(f"{c['id']}: {a.gate} recorded; gate {gate_state(c)}")


def cmd_pending(_a) -> None:
    for c in load_candidates():
        if c["stage"] == "new":
            missing = [k for k in ("novelty", "screen", "value", "potential") if k not in c.get("gate", {})]
            print(f"{c['id']}  src {c['source']}  missing {','.join(missing)}  {c['title']}")


def cmd_queue(a) -> None:
    cs = [c for c in load_candidates() if c["stage"] == "gated"
          and (not a.direction or c.get("direction") == a.direction)]
    rows = lane_rows(cs)
    print(f"Bets lane ({len(rows['bet'])}; {LANE_SHARE['bet']:.0%} of effort). Not ranked by p: "
          "sheet, champion, upside, then cheapest fatal test.")
    for c in rows["bet"][: a.top]:
        days = effective(c, "fatal_test_days")
        tag = ("sheet" if has_sheet(c) else "NEEDS SHEET") + (" contested" if contested(c) else "")
        print(f"  up {effective(c, 'upside') or '-':<3} fatal {str(days) + 'd' if days is not None else '-':<5} "
              f"p {effective(c, 'plausibility') or '-':<4} {tag:<18} {c['id']}  "
              f"[{c['source']}/{c.get('direction') or 'unassigned'}]  {c['title']}")
    print(f"Steps lane ({len(rows['step'])}; {LANE_SHARE['step']:.0%} of effort). Band by EV = rung × p × "
          "(0.5 + novelty); order inside a band is a fixed lottery, not a rank.")
    for c in rows["step"][: a.top]:
        print(f"  {step_band(c)}  ev {ev_score(c):<6} {potential_tag(c)}  {c['id']}  "
              f"[{c['source']}/{c.get('direction') or 'unassigned'}]  {c['title']}")
    shown = {c["id"] for r in rows.values() for c in r[: a.top]}
    explore = [c for c in cs if c.get("explore") and c["id"] not in shown]
    print(f"Explore sample ({len(explore)}; shown regardless of score, incl. gate kills):")
    for c in explore:
        print(f"  {gate_state(c):>6}  {c['id']}  [{c['source']}/{c.get('direction') or 'unassigned'}]  {c['title']}")
    off = sum(1 for c in cs if lane(c) == "off")
    if off:
        print(f"Off path: {off} gated candidates only concern other people's methods (in neither lane).")
    unassigned = sum(1 for c in cs if not c.get("direction"))
    if unassigned:
        print(f"Unassigned: {unassigned} gated candidates fit no direction — review for a new direction.")


def cmd_lane(a) -> None:
    cs = load_candidates()
    c = get(cs, a.cid)
    if a.lane not in LANES:
        raise LabError(f"--lane must be one of {LANES}")
    if len((a.why or "").split()) < 8:
        raise LabError("--why must say what we would own if it works (≥ 8 words)")
    c["lane"] = {"lane": a.lane, "why": a.why, "by": a.by or "agent", "at": now()}
    c["history"].append({"at": now(), "stage": c["stage"], "lane": a.lane})
    save_candidates(cs)
    print(f"{c['id']}: lane {a.lane}")


def check_sheet(sheet: dict) -> list[str]:
    errs = [f"{k}: answer '{HEILMEIER_Q[k]}' in at least 8 words" for k in HEILMEIER
            if len(str(sheet.get(k) or "").split()) < 8]
    if not isinstance(sheet.get("upside"), (int, float)) or not 1 <= sheet["upside"] <= 5:
        errs.append("upside must be 1-5 on the IMPACT scale: " + "; ".join(f"{k} {v}" for k, v in IMPACT.items()))
    if not isinstance(sheet.get("fatal_test_days"), (int, float)) or not 0.5 <= sheet["fatal_test_days"] <= 60:
        errs.append("fatal_test_days must be a cost in days, 0.5-60")
    for k, n in (("insight", 8), ("fatal_test", 8), ("no_go_check", 8)):
        if len(str(sheet.get(k) or "").split()) < n:
            errs.append(f"{k} needs at least {n} words")
    return errs


def cmd_bet(a) -> None:
    cs = load_candidates()
    c = get(cs, a.cid)
    sheet = json.loads(Path(a.sheet).read_text(encoding="utf-8"))
    errs = check_sheet(sheet)
    if errs:
        raise LabError("bet sheet incomplete:\n  " + "\n  ".join(errs))
    keep = HEILMEIER + ("upside", "insight", "fatal_test", "fatal_test_days", "no_go_check")
    c.setdefault("gate", {})["bet"] = {**{k: sheet[k] for k in keep}, "by": a.by or sheet.get("by") or "agent",
                                       "status": "draft", "at": now()}
    new_lane = "bet" if sheet["upside"] >= 4 else "step"
    c["lane"] = {"lane": new_lane, "by": a.by or "agent", "at": now(),
                 "why": f"bet sheet: upside {sheet['upside']}" + ("" if new_lane == "bet" else
                        ", below 4: if it works we own no method that beats a strong baseline")}
    save_candidates(cs)
    print(f"{c['id']}: bet sheet recorded (upside {sheet['upside']}, fatal test {sheet['fatal_test_days']} days); "
          f"lane {new_lane}")


def cmd_panel(a) -> None:
    """Import a multi-model panel run: one JSON record per (candidate, criterion)."""
    cs = load_candidates()
    by_id = {c["id"]: c for c in cs}
    n, skipped = 0, set()
    run = Path(a.path).stem
    for line in Path(a.path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        cid = r.get("id") or r.get("candidate") or r.get("entity")
        crit = r.get("criterion")
        if cid not in by_id or crit not in PANEL_CRITERIA:
            skipped.add(f"{cid}:{crit}")
            continue
        by_id[cid].setdefault("gate", {}).setdefault("panel", {})[crit] = {
            "median": r.get("median"), "spread": r.get("spread"), "contested": bool(r.get("contested")),
            "scores": r.get("scores") or {}, "run": r.get("run") or run, "at": now()}
        n += 1
    save_candidates(cs)
    print(f"panel {run}: {n} scores imported" + (f"; skipped {len(skipped)} (unknown id or criterion)" if skipped else ""))


def move(cs: list[dict], c: dict, stage: str, **extra) -> None:
    c["stage"] = stage
    c["history"].append({"at": now(), "stage": stage, **extra})
    save_candidates(cs)


def cmd_pick(a) -> None:
    cs = load_candidates()
    c = get(cs, a.cid)
    if c["stage"] != "gated":
        raise LabError(f"{c['id']} is {c['stage']}; only gated candidates can be picked")
    if gate_state(c) == "killed" and not c.get("explore"):
        raise LabError(f"{c['id']} was killed by the gate and is not in the explore sample")
    move(cs, c, "picked", by=a.by)
    print(f"{c['id']} picked by {a.by}; open it with /qml-lab new --from-backlog {c['id']}")


def cmd_link(a) -> None:
    cs = load_candidates()
    c = get(cs, a.cid)
    if c["stage"] != "picked":
        raise LabError(f"{c['id']} is {c['stage']}; link a picked candidate")
    c["thread"] = a.thread
    move(cs, c, "program", thread=a.thread)
    print(f"{c['id']} → {a.thread}")


def cmd_outcome(a) -> None:
    if a.furthest not in FURTHEST:
        raise LabError(f"--furthest must be one of {FURTHEST}")
    if a.rung is not None and a.rung not in RUNGS:
        raise LabError("--rung must be 1–6")
    cs = load_candidates()
    c = get(cs, a.cid)
    c["outcome"] = {"furthest": a.furthest, "rung": a.rung, "at": now()}
    move(cs, c, "closed", furthest=a.furthest, rung=a.rung)
    print(f"{c['id']} closed at {a.furthest}" + (f", landed rung {a.rung}" if a.rung else ""))


def cmd_relate(a) -> None:
    ds = {d["id"] for d in load_directions()}
    for x in (a.a, a.b):
        if x not in ds:
            raise LabError(f"no direction {x}")
    if a.a == a.b:
        raise LabError("a relation needs two different directions")
    if a.kind not in RELATION_KINDS:
        raise LabError(f"--kind must be one of {RELATION_KINDS}")
    if a.proposal not in PROPOSALS:
        raise LabError(f"--proposal must be one of {PROPOSALS}")
    if a.status not in RELATION_STATUS:
        raise LabError(f"--status must be one of {RELATION_STATUS}")
    if a.kind == "dependent" and a.proposal == "keep":
        raise LabError("dependent directions are not separate directions: propose merge or move, or change --kind")
    if len((a.note or "").split()) < 8:
        raise LabError("--note must say what the dependency is (≥ 8 words)")
    if (a.proposal == "merge") != bool(a.into):
        raise LabError("a merge needs --into (the direction that stays); only a merge takes --into")
    if a.into and a.into not in (a.a, a.b):
        raise LabError("--into must be one of the two directions")
    cids = {c["id"]: c for c in load_candidates()}
    moves = []
    for m in a.move or []:
        cid, _, to = m.partition(":")
        if cid not in cids or to not in ds:
            raise LabError(f"--move {m}: want CID:DIRECTION with a known candidate and direction")
        moves.append({"id": cid, "to": to})
    for e in a.evidence or []:
        if e not in cids:
            raise LabError(f"--evidence {e}: no such candidate")
    rs = [r for r in load_relations() if tuple(sorted((r["a"], r["b"]))) != tuple(sorted((a.a, a.b)))]
    rs.append({"a": a.a, "b": a.b, "kind": a.kind, "proposal": a.proposal, "status": a.status,
               "evidence": a.evidence or [], "moves": moves, "into": a.into, "note": a.note, "by": a.by or "agent", "at": now()})
    save_relations(sorted(rs, key=lambda r: (r["a"], r["b"])))
    print(f"relation {a.a} ~ {a.b}: {a.kind}, proposal {a.proposal} ({a.status})")


def cmd_independence(_a) -> None:
    ds, cs, rs = load_directions(), load_candidates(), load_relations()
    sig = independence_signals(ds, cs)
    pairs = sorted(set(sig) | {tuple(sorted((r["a"], r["b"]))) for r in rs})
    unjudged = 0
    for k in pairs:
        s = sig.get(k, {"cross_requires": [], "misfiled": [], "shared_base": []})
        r = relation_for(rs, *k)
        judged = f"{r['kind']}, {r['proposal']} ({r['status']})" if r else "NOT JUDGED"
        unjudged += r is None
        print(f"{k[0]} ~ {k[1]}: {judged}")
        for name in ("cross_requires", "misfiled", "shared_base"):
            if s[name]:
                print(f"    {name:<15} {', '.join(s[name])}")
    print(f"\n{len(pairs)} pairs with signals or a recorded relation; {unjudged} not judged. "
          "A pair with cross_requires needs a relation before `validate` passes.")


def cmd_require(a) -> None:
    cs = load_candidates()
    c, on = get(cs, a.cid), get(cs, a.on)
    if c["id"] == on["id"]:
        raise LabError("a candidate cannot require itself")
    reqs = [r for r in c.get("requires") or [] if r["id"] != on["id"]]
    if not a.drop:
        if len((a.why or "").split()) < 6:
            raise LabError("--why must say what the prerequisite decides for this candidate (≥ 6 words)")
        reqs.append({"id": on["id"], "why": a.why})
    c["requires"] = reqs
    start_order(cs, c.get("direction"))           # raises on a cycle before anything is saved
    save_candidates(cs)
    print(f"{c['id']} " + ("no longer requires" if a.drop else "requires") + f" {on['id']}"
          + ("" if c.get("direction") == on.get("direction") else "  (cross-direction: record a relation)"))


def cmd_path(a) -> None:
    """Mark a candidate on or off the path to its direction's own target algorithm."""
    cs = load_candidates()
    c = get(cs, a.cid)
    if a.off and len((a.why or "").split()) < 6:
        raise LabError("--off needs --why: what the candidate does instead of advancing our algorithm (≥ 6 words)")
    c["path"] = {"off": bool(a.off), "why": a.why or "", "at": now()}
    save_candidates(cs)
    print(f"{c['id']}: " + ("off path" if a.off else "on path"))


def cmd_decide(a) -> None:
    """Record a person's decision on a relation proposal. Applying it is `move` / `direction set`."""
    if a.status not in ("accepted", "rejected"):
        raise LabError("--status must be accepted or rejected")
    rs = load_relations()
    r = relation_for(rs, a.a, a.b)
    if not r:
        raise LabError(f"no relation {a.a} ~ {a.b}")
    r["status"] = a.status
    r["decided"] = {"by": a.by, "at": now()}
    save_relations(rs)
    print(f"relation {a.a} ~ {a.b}: {a.status} by {a.by}")


def cmd_move(a) -> None:
    """Apply a move or merge a person accepted: change a candidate's direction, with history."""
    if a.to not in {d["id"] for d in load_directions()}:
        raise LabError(f"no direction {a.to}")
    if len((a.reason or "").split()) < 4:
        raise LabError("--reason must name the accepted relation or decision (≥ 4 words)")
    cs = load_candidates()
    c = get(cs, a.cid)
    old = c.get("direction")
    c["direction"] = a.to
    c["history"].append({"at": now(), "stage": c["stage"], "moved": {"from": old, "to": a.to}, "reason": a.reason})
    start_order(cs, a.to)
    save_candidates(cs)
    print(f"{c['id']}: {old} → {a.to}")


def cmd_order(a) -> None:
    ds, cs = load_directions(), load_candidates()
    targets = [d for d in ranked_directions(ds) if not a.direction or d["id"] == a.direction]
    for d in targets:
        print(f"{d['id']}  (score {direction_score(d) if d.get('assessment') else '-'})")
        ls = load_lines()
        for step, c in start_order(cs, d["id"], ls):
            reqs = ",".join(requires_ids(c))
            why = blocked_reason(c, ls)
            val = (c.get("gate") or {}).get("value")
            tag = (f"bet {'fatal ' + str(effective(c, 'fatal_test_days')) + 'd' if has_sheet(c) else 'no sheet'}"
                   if lane(c) == "bet" else (f"step {step_band(c)}" if val else "unscored"))
            print(f"  {step:>2}. {tag:<16} {c['id']}  {c['title']}"
                  + (f"   after {reqs}" if reqs else "") + (f"   [waits: {why}]" if why else ""))


def tally(cs: list[dict], key) -> dict:
    rows: dict = defaultdict(Counter)
    for c in cs:
        r = rows[key(c)]
        r["added"] += 1
        gs = gate_state(c)
        r["gate_pending"] += gs == "pending"
        r["gate_killed"] += gs == "killed"
        r["gate_passed"] += gs == "passed"
        r["picked"] += c["stage"] in ("picked", "program", "closed")
        r["program"] += c["stage"] in ("program", "closed")
        r["rung"] += bool(c.get("outcome") and c["outcome"].get("rung"))
    return rows


def cmd_report(_a) -> None:
    cs = load_candidates()
    cols = ("added", "gate_pending", "gate_killed", "gate_passed", "picked", "program", "rung")
    for title, key in (("source", lambda c: f"{c['source']} {SOURCES[c['source']]}"),
                       ("region", lambda c: c.get("region", "other")),
                       ("direction", lambda c: c.get("direction") or "unassigned"),
                       ("potential, split by target rung (calibration: does a higher band reach further?)",
                        lambda c: f"{potential_band(c)} · rung "
                        + ("1-2" if ((c.get("gate") or {}).get("value") or {}).get("rung", 1) <= 2 else "3-6")),
                       ("evidence class", lambda c: ((c.get("gate") or {}).get("potential") or {})
                        .get("evidence_class", "not scored"))):
        print(f"\nBy {title}")
        print(f"  {'':<30}" + "".join(f"{h:>13}" for h in cols))
        for k, r in sorted(tally(cs, key).items()):
            print(f"  {k:<30}" + "".join(f"{r[h]:>13}" for h in cols))
    ex = [c for c in cs if c.get("explore") and gate_state(c) == "killed" and c.get("outcome")]
    if ex:
        good = sum(1 for c in ex if c["outcome"].get("rung"))
        print(f"\nGate false-kill check: {good} of {len(ex)} explored gate kills landed a rung")


def validate() -> list[str]:
    errs = []
    ds = load_directions()
    dids = {d["id"] for d in ds}
    for d in ds:
        if d.get("status") not in DIRECTION_STATUS:
            errs.append(f"direction {d.get('id')}: bad status")
        if d.get("target_rung") not in RUNGS:
            errs.append(f"direction {d.get('id')}: bad target_rung")
    seen = set()
    for c in load_candidates():
        cid = c.get("id")
        if cid in seen:
            errs.append(f"{cid}: duplicate id")
        seen.add(cid)
        if c.get("source") not in SOURCES:
            errs.append(f"{cid}: bad source")
        if c.get("stage") not in STAGES:
            errs.append(f"{cid}: bad stage")
        if c.get("direction") and c["direction"] not in dids:
            errs.append(f"{cid}: unknown direction {c['direction']}")
        pot = (c.get("gate") or {}).get("potential")
        if pot and (set(pot.get("answers", {})) != set(POTENTIAL)
                    or any(v not in (0, 1, 2) for v in pot["answers"].values())
                    or pot.get("evidence_class") not in EVIDENCE):
            errs.append(f"{cid}: bad potential profile")
        bet = (c.get("gate") or {}).get("bet")
        if bet:
            errs.extend(f"{cid}: bet sheet {e}" for e in check_sheet(bet))
        if (c.get("lane") or {}).get("lane") not in (None, *LANES):
            errs.append(f"{cid}: bad lane")
        if c.get("stage") == "program" and not c.get("thread"):
            errs.append(f"{cid}: stage program without a thread")
        for r in c.get("requires") or []:
            if r.get("id") == cid or not r.get("why"):
                errs.append(f"{cid}: bad requires entry {r}")
    cs = load_candidates()
    known = {c["id"] for c in cs}
    for c in cs:
        for r in requires_ids(c):
            if r not in known:
                errs.append(f"{c['id']}: requires unknown candidate {r}")
    for d in ds:
        try:
            start_order(cs, d["id"])
        except LabError as e:
            errs.append(f"direction {d['id']}: {e}")
        a = d.get("assessment")
        if a and not (0 <= a.get("plausibility", -1) <= 1 and 1 <= a.get("impact", 0) <= 5
                      and a.get("confidence") in SCORE_CONFIDENCE):
            errs.append(f"direction {d['id']}: bad assessment")
    lids = set()
    for ln in load_lines():
        if ln.get("id") in lids:
            errs.append(f"line {ln.get('id')}: duplicate id")
        lids.add(ln.get("id"))
        if ln.get("direction") not in dids or ln.get("status") not in LINE_STATUS:
            errs.append(f"line {ln.get('id')}: unknown direction or bad status")
        lt = ln.get("last_test")
        if lt and next((c for c in cs if c["id"] == lt.get("cid")), {}).get("line") != ln.get("id"):
            errs.append(f"line {ln.get('id')}: last test {lt.get('cid')} is not in the line")
    for c in cs:
        if c.get("line") and c["line"] not in lids:
            errs.append(f"{c['id']}: unknown line {c['line']}")
    rs = load_relations()
    for r in rs:
        if r.get("a") not in dids or r.get("b") not in dids:
            errs.append(f"relation {r.get('a')} ~ {r.get('b')}: unknown direction")
        if r.get("kind") not in RELATION_KINDS or r.get("proposal") not in PROPOSALS \
                or r.get("status") not in RELATION_STATUS:
            errs.append(f"relation {r.get('a')} ~ {r.get('b')}: bad kind, proposal or status")
    for k, s in independence_signals(ds, cs).items():
        if s["cross_requires"] and not relation_for(rs, *k):
            errs.append(f"directions {k[0]} ~ {k[1]}: cross-direction requires {s['cross_requires']} "
                        "with no recorded relation (run `relate`)")
    return errs


# --- explainers (C13 phase 4) --------------------------------------------------------------
# One markdown page per direction and candidate under indexes/backlog/explainers/. Written by the
# explainer role, signed by the explanation-checker. The renderer in qml_artifacts lays them out;
# keep its claim_hash and bet rules in step with these.
BETS = _pack.bets(PACK)
BET_NAMES = set(BETS.values()) | {"unscreened", "mixed"}
CASE = PACK["case"]                     # the honest "why this domain's method" field, e.g. quantum_case
CASE_FIELD = CASE["field"]
CASE_VALUES = tuple(CASE["values"])
QUANTUM_CASE = CASE_VALUES              # legacy name
CHECK_STATUS = ("draft", "signed")
CONFIDENCE = ("speculative", "plausible", "observed")
CAND_HEADINGS = list(PACK["explainer_headings"]["candidate"])
DIR_HEADINGS = list(PACK["explainer_headings"]["direction"])
WORDS = {"candidate": (450, 1100), "direction": (800, 1700)}
# "exponential speedup" stays allowed: kill tests must name the speedup they try to dequantize.
ADVANTAGE_WORDS = re.compile(r"\b(outperform\w*|beats? classical|superior|revolutionary)\b", re.I)
HYPE_WORDS = re.compile(r"\b(breakthrough|unprecedented|game[- ]chang\w*)\b", re.I)
ARXIV_RE = re.compile(r"arXiv:\s?(\d{4}\.\d{4,5})")


def explainer_dir() -> Path:
    return root() / "explainers"


def expected_bet(c: dict) -> str:
    rung = ((c.get("gate") or {}).get("value") or {}).get("rung")
    return BETS.get(rung, "unscreened")


def claim_hash(entity: dict, kind: str) -> str:
    """Hash of what an explainer explains; a change makes the page stale."""
    if kind == "direction":
        parts = [entity.get(k) or "" for k in ("title", "thesis", "close_criteria", "status")]
    else:
        g = entity.get("gate") or {}
        parts = [entity.get("title") or "", entity.get("claim") or ""] + \
                [(g.get(k) or {}).get("note") or "" for k in ("screen", "value", "potential")]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:12]


def parse_explainer(text: str) -> tuple[dict, str]:
    """Flat front matter (`key: value`, lists as `[a, b]`) and the body."""
    if not text.startswith("---\n"):
        raise LabError("no front matter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise LabError("unterminated front matter")
    meta = {}
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        k, sep, v = line.partition(":")
        if not sep:
            raise LabError(f"bad front matter line {line!r}")
        v = v.strip()
        if v.startswith("[") and v.endswith("]"):
            v = [x.strip() for x in v[1:-1].split(",") if x.strip()]
        meta[k.strip()] = v
    return meta, text[end + 5:]


def explainer_path(kind: str, eid: str) -> Path:
    return explainer_dir() / ("directions" if kind == "direction" else "candidates") / f"{eid}.md"


def lint_explainer(path: Path, entity: dict, kind: str) -> list[str]:
    name = f"{kind} {entity['id']}"
    try:
        meta, body = parse_explainer(path.read_text(encoding="utf-8"))
    except LabError as e:
        return [f"{name}: explainer {e}"]
    errs = []
    if meta.get("id") != entity["id"] or meta.get("kind") != kind:
        errs.append(f"{name}: explainer id/kind mismatch")
    bet, qc = meta.get("bet"), meta.get(CASE_FIELD)
    if bet not in BET_NAMES:
        errs.append(f"{name}: bad bet {bet!r}")
    if qc not in CASE_VALUES:
        errs.append(f"{name}: bad {CASE_FIELD} {qc!r}")
    if meta.get("check_status") not in CHECK_STATUS:
        errs.append(f"{name}: bad check_status")
    if meta.get("check_status") == "signed" and meta.get("checked_by") in (None, "", meta.get("written_by")):
        errs.append(f"{name}: signed without a separate checker")
    if meta.get("confidence") not in CONFIDENCE:
        errs.append(f"{name}: bad confidence")
    tag = meta.get("tagline") or ""
    if not tag or len(tag) > 140:
        errs.append(f"{name}: tagline missing or over 140 characters")
    if kind == "candidate":
        want = expected_bet(entity)
        if bet != want:
            errs.append(f"{name}: bet {bet} but value rung says {want}")
        pot = ((entity.get("gate") or {}).get("potential") or {}).get("answers") or {}
        strong_req, plaus_req = CASE["strong_requires"], CASE["plausible_requires"]
        if bet in CASE["low_bets"] and qc in ("plausible", "strong"):
            errs.append(f"{name}: {CASE_FIELD} {qc} on a {bet}")
        if qc == "strong" and not (bet in CASE["strong_bets"]
                                   and all(pot.get(k) == v for k, v in strong_req.items())):
            need = " and ".join(f"{k}={v}" for k, v in strong_req.items())
            errs.append(f"{name}: {CASE_FIELD} strong needs an advantage bet with {need}")
        if qc == "plausible" and pot and any(pot.get(k, 0) < v for k, v in plaus_req.items()):
            low = ",".join(f"{k}=0" if v == 1 else f"{k}<{v}" for k, v in plaus_req.items())
            errs.append(f"{name}: {CASE_FIELD} plausible with {low}")
    heads = re.findall(r"^## (.+?)\s*$", body, re.M)
    want_heads = DIR_HEADINGS if kind == "direction" else CAND_HEADINGS
    if heads != want_heads:
        errs.append(f"{name}: headings {heads} != {want_heads}")
    n = len(re.findall(r"\b\w[\w'-]*\b", body))
    lo, hi = WORDS[kind]
    if not lo <= n <= hi:
        errs.append(f"{name}: {n} words, want {lo}-{hi}")
    if qc not in ("plausible", "strong") and ADVANTAGE_WORDS.search(body):
        errs.append(f"{name}: advantage wording {ADVANTAGE_WORDS.search(body).group(0)!r} with {CASE_FIELD} {qc}")
    if HYPE_WORDS.search(body):
        errs.append(f"{name}: hype word {HYPE_WORDS.search(body).group(0)!r}")
    srcs = {s.replace("arXiv:", "").strip() for s in meta.get("sources") or [] if isinstance(s, str)}
    missing = sorted(set(ARXIV_RE.findall(body)) - srcs)
    if missing:
        errs.append(f"{name}: arXiv ids cited but not in sources: {missing}")
    return errs


def explainer_state(entity: dict, kind: str) -> str:
    p = explainer_path(kind, entity["id"])
    if not p.exists():
        return "missing"
    try:
        meta, _ = parse_explainer(p.read_text(encoding="utf-8"))
    except LabError:
        return "broken"
    if meta.get("claim_hash") != claim_hash(entity, kind):
        return "stale"
    return meta.get("check_status") or "draft"


def validate_explainers() -> list[str]:
    errs = []
    for kind, ents in (("direction", load_directions()), ("candidate", load_candidates())):
        for e in ents:
            p = explainer_path(kind, e["id"])
            if p.exists():
                errs += lint_explainer(p, e, kind)
    known = {("directions", d["id"]) for d in load_directions()} | {("candidates", c["id"]) for c in load_candidates()}
    for p in sorted(explainer_dir().glob("*/*.md")) if explainer_dir().exists() else []:
        if (p.parent.name, p.stem) not in known:
            errs.append(f"orphan explainer {p.parent.name}/{p.name}")
    return errs


def cmd_explain_hash(a) -> None:
    ds = {d["id"]: d for d in load_directions()}
    if a.id in ds:
        print(claim_hash(ds[a.id], "direction"))
    else:
        print(claim_hash(get(load_candidates(), a.id), "candidate"))


def cmd_explain_status(a) -> None:
    rows = [("direction", d) for d in load_directions()] + [("candidate", c) for c in load_candidates()]
    tally = Counter()
    for kind, e in rows:
        st = explainer_state(e, kind)
        tally[st] += 1
        if st != "signed":
            print(f"{st:<8} {kind:<9} {e['id']}  {e.get('title', '')}")
    print("\n" + ", ".join(f"{k} {v}" for k, v in sorted(tally.items())))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("direction"); dsub = d.add_subparsers(dest="dcmd", required=True)
    da = dsub.add_parser("add")
    for f in ("--id", "--title", "--thesis", "--close-criteria"):
        da.add_argument(f, required=True)
    da.add_argument("--target-rung", type=int, required=True)
    da.add_argument("--share", type=float); da.add_argument("--cards")
    ds = dsub.add_parser("set"); ds.add_argument("id"); ds.add_argument("--status", required=True)
    ds.add_argument("--reason", required=True)
    dsub.add_parser("list")
    dsc = dsub.add_parser("score"); dsc.add_argument("id")
    dsc.add_argument("--plausibility", type=float, required=True); dsc.add_argument("--impact", type=float, required=True)
    dsc.add_argument("--confidence", required=True); dsc.add_argument("--plausibility-note", required=True)
    dsc.add_argument("--impact-note", required=True); dsc.add_argument("--by")
    dsub.add_parser("rank")
    de = dsub.add_parser("edit"); de.add_argument("id"); de.add_argument("--title"); de.add_argument("--thesis")
    de.add_argument("--summary"); de.add_argument("--payoff"); de.add_argument("--target")
    pa = sub.add_parser("path"); pa.add_argument("cid"); g_ = pa.add_mutually_exclusive_group(required=True)
    g_.add_argument("--off", action="store_true"); g_.add_argument("--on", action="store_true"); pa.add_argument("--why")
    de.add_argument("--reason", required=True)
    dc = sub.add_parser("decide"); dc.add_argument("a"); dc.add_argument("b")
    dc.add_argument("--status", required=True); dc.add_argument("--by", required=True)
    mv = sub.add_parser("move"); mv.add_argument("cid"); mv.add_argument("--to", required=True)
    mv.add_argument("--reason", required=True)
    rl = sub.add_parser("relate"); rl.add_argument("a"); rl.add_argument("b")
    for f in ("--kind", "--proposal", "--note"):
        rl.add_argument(f, required=True)
    rl.add_argument("--evidence", nargs="*"); rl.add_argument("--move", nargs="*")
    rl.add_argument("--status", default="proposed"); rl.add_argument("--by"); rl.add_argument("--into")
    sub.add_parser("independence")
    rq = sub.add_parser("require"); rq.add_argument("cid"); rq.add_argument("--on", required=True)
    rq.add_argument("--why"); rq.add_argument("--drop", action="store_true")
    od = sub.add_parser("order"); od.add_argument("--direction")
    ad = sub.add_parser("add")
    for f in ("--title", "--claim", "--source", "--base"):
        ad.add_argument(f, required=True)
    for f in ("--direction", "--region", "--by"):
        ad.add_argument(f)
    ad.add_argument("--force", action="store_true")
    sc = sub.add_parser("score"); sc.add_argument("cid"); sc.add_argument("--gate", required=True)
    sc.add_argument("--score", type=float); sc.add_argument("--prior-exists", action="store_true")
    sc.add_argument("--evidence", nargs="*"); sc.add_argument("--verdict"); sc.add_argument("--gates")
    sc.add_argument("--rung", type=int); sc.add_argument("--p", type=float); sc.add_argument("--note")
    sc.add_argument("--approved-claim")
    sc.add_argument("--answers"); sc.add_argument("--evidence-class")
    ln = sub.add_parser("lane"); ln.add_argument("cid"); ln.add_argument("--lane", required=True)
    ln.add_argument("--why", required=True); ln.add_argument("--by")
    bt = sub.add_parser("bet"); bt.add_argument("cid"); bt.add_argument("--sheet", required=True); bt.add_argument("--by")
    pn = sub.add_parser("panel"); pn.add_argument("path")
    sub.add_parser("pending")
    q = sub.add_parser("queue"); q.add_argument("--direction"); q.add_argument("--top", type=int, default=10)
    p = sub.add_parser("pick"); p.add_argument("cid"); p.add_argument("--by", required=True)
    l = sub.add_parser("link"); l.add_argument("cid"); l.add_argument("--thread", required=True)
    o = sub.add_parser("outcome"); o.add_argument("cid"); o.add_argument("--furthest", required=True)
    o.add_argument("--rung", type=int)
    sub.add_parser("report"); v = sub.add_parser("validate"); v.add_argument("--explainers", action="store_true")
    eh = sub.add_parser("explain-hash"); eh.add_argument("id"); sub.add_parser("explain-status")
    li = sub.add_parser("line"); lsub = li.add_subparsers(dest="lcmd", required=True)
    la = lsub.add_parser("add")
    for f in ("--id", "--direction", "--title", "--mechanism"):
        la.add_argument(f, required=True)
    la.add_argument("--by")
    lt_ = lsub.add_parser("tag"); lt_.add_argument("id"); lt_.add_argument("cids", nargs="+")
    lst = lsub.add_parser("set"); lst.add_argument("id"); lst.add_argument("--status", required=True)
    lst.add_argument("--reason", required=True); lst.add_argument("--by", required=True)
    llt = lsub.add_parser("last-test"); llt.add_argument("id"); llt.add_argument("--cid", required=True)
    llt.add_argument("--kill", required=True); llt.add_argument("--by", required=True)
    lsub.add_parser("list")
    le = sub.add_parser("learn"); le.add_argument("sid")
    le.add_argument("--disposition", choices=("close", "keep"))
    rv = sub.add_parser("review"); rv.add_argument("cid"); rv.add_argument("--study", required=True)
    rv.add_argument("--link", action="store_true", help="review a sibling tagged after release")
    rv.add_argument("--effect", required=True); rv.add_argument("--why", required=True); rv.add_argument("--by")
    a = ap.parse_args()
    if a.cmd == "validate":
        errs = validate() + (validate_explainers() if a.explainers else [])
        if errs:
            raise LabError(f"{len(errs)} backlog problem(s):\n  " + "\n  ".join(errs))
        print(f"backlog OK — {len(load_directions())} directions, {len(load_candidates())} candidates")
        return 0
    {"direction": cmd_direction, "add": cmd_add, "score": cmd_score, "pending": cmd_pending,
     "queue": cmd_queue, "pick": cmd_pick, "link": cmd_link, "outcome": cmd_outcome,
     "report": cmd_report, "relate": cmd_relate, "independence": cmd_independence,
     "require": cmd_require, "order": cmd_order, "move": cmd_move, "decide": cmd_decide, "path": cmd_path, "lane": cmd_lane, "bet": cmd_bet,
     "panel": cmd_panel, "explain-hash": cmd_explain_hash, "explain-status": cmd_explain_status,
     "line": cmd_line, "learn": cmd_learn, "review": cmd_review}[a.cmd](a)
    return 0


if __name__ == "__main__":
    main_wrapper(main)
