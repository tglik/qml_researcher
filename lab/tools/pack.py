"""Domain pack: what the engine needs to know about one research field.

The engine (backlog, ingest, study lifecycle, panel, traces) is domain-neutral. Everything that is
specific to a field — its result ladder, bet kinds, the "case" an explainer must state honestly, the
screening criteria every judge reads, the panel's lab context — lives in a pack directory with a
`pack.json` (schema `lab-pack@1`, see domains/README.md).

Which pack is active, first match wins:
    1. $LAB_PACK                          a pack.json or a directory holding one
    2. {output_root}/pack/pack.json       the domain's artifacts repo carries its own pack
    3. domains/qml/pack.json              stage-1 default, so existing QML setups need no change

    python -m lab.tools.pack show            # active pack id, source, rungs, bets, files
    python -m lab.tools.pack path <key>      # absolute path of a pack file (criteria, potential, …)
    python -m lab.tools.pack check [PATH]    # validate a pack.json
    python -m lab.tools.pack brief [ROLE]    # what a role or skill must read and use for this domain

Role and skill files were written for the QML pack. Each one that the study / ingest path uses
starts by running `pack brief`: for the QML pack it says "applies as written"; for another pack it
names that pack's criteria, case field, bet kinds and headings, and prints the pack's overlay for
the role (`roles/<role>.md` in the pack), which replaces the QML-specific parts of the role file.
"""
from __future__ import annotations

import argparse
import json
import os
from functools import lru_cache
from pathlib import Path

from .common import REPO, LabError, main_wrapper, output_root

DEFAULT = REPO / "domains" / "qml" / "pack.json"
REQUIRED = ("schema", "id", "title", "lab_context", "regions", "rungs", "bets", "bet_rungs",
            "potential", "case", "explainer_headings", "files")
CASE_KEYS = ("field", "values", "heading", "low_bets", "strong_bets", "strong_requires",
             "plausible_requires")


def locate() -> Path:
    env = os.environ.get("LAB_PACK", "").strip()
    if env:
        p = Path(env).expanduser()
        p = p / "pack.json" if p.is_dir() else p
        if not p.exists():
            raise LabError(f"LAB_PACK points to {p}, which does not exist")
        return p.resolve()
    try:
        p = output_root() / "pack" / "pack.json"
        if p.exists():
            return p.resolve()
    except (OSError, KeyError, ValueError):
        pass
    return DEFAULT.resolve()


def validate(d: dict, where: str = "pack") -> dict:
    missing = [k for k in REQUIRED if k not in d]
    if missing:
        raise LabError(f"{where}: missing keys {missing}")
    if d["schema"] != "lab-pack@1":
        raise LabError(f"{where}: schema {d['schema']!r}, want 'lab-pack@1'")
    rungs = {int(k): v for k, v in d["rungs"].items()}
    bets = {int(k): v for k, v in d["bets"].items()}
    if set(bets) != set(rungs):
        raise LabError(f"{where}: bets must name one bet kind per rung")
    if not set(d["bet_rungs"]) <= set(rungs):
        raise LabError(f"{where}: bet_rungs not in rungs")
    case = d["case"]
    if [k for k in CASE_KEYS if k not in case]:
        raise LabError(f"{where}: case needs {CASE_KEYS}")
    kinds = set(bets.values())
    if not set(case["low_bets"]) <= kinds or not set(case["strong_bets"]) <= kinds:
        raise LabError(f"{where}: case.low_bets / strong_bets must be bet kinds")
    if not set(case["strong_requires"]) | set(case["plausible_requires"]) <= set(d["potential"]):
        raise LabError(f"{where}: case requirements must name potential questions")
    for kind in ("candidate", "direction"):
        heads = d["explainer_headings"].get(kind) or []
        if case["heading"] not in heads:
            raise LabError(f"{where}: {kind} headings must include the case heading {case['heading']!r}")
    return d


@lru_cache(maxsize=None)
def _load(path: str) -> dict:
    p = Path(path)
    d = validate(json.loads(p.read_text(encoding="utf-8")), str(p))
    d = dict(d)
    d["_dir"] = str(p.parent)
    d["_path"] = str(p)
    return d


def load() -> dict:
    return _load(str(locate()))


def rungs(pk: dict | None = None) -> dict[int, str]:
    return {int(k): v for k, v in (pk or load())["rungs"].items()}


def bets(pk: dict | None = None) -> dict[int, str]:
    return {int(k): v for k, v in (pk or load())["bets"].items()}


def file(key: str, pk: dict | None = None) -> Path:
    pk = pk or load()
    rel = pk["files"].get(key)
    if not rel:
        raise LabError(f"pack {pk['id']} has no file {key!r}")
    return (Path(pk["_dir"]) / rel).resolve()


def overlay(role: str, pk: dict | None = None) -> Path | None:
    pk = pk or load()
    rel = pk["files"].get("roles")
    if not rel or not role:
        return None
    p = (Path(pk["_dir"]) / rel / f"{role}.md").resolve()
    return p if p.exists() else None


def brief(role: str | None = None, pk: dict | None = None) -> str:
    pk = pk or load()
    case = pk["case"]
    lines = [f"Domain pack: {pk['id']} ({pk['title']}), {pk['_path']}"]
    if pk["id"] == "qml":
        lines.append("This is the QML pack the role and skill files were written for: they apply as written.")
        return "\n".join(lines) + "\n"
    lines.append("The role and skill files were written for the QML pack. For this domain, wherever they name a "
                 "QML file, field or term, use the pack's instead:")
    for k in pk["files"]:
        lines.append(f"  {k}: {file(k, pk)}")
    lines.append(f"  where a file says 'the five QML criteria' or criteria/qml_domain.md -> the criteria file above")
    lines.append(f"  where a file says criteria/advantage_potential.md -> the potential file above "
                 f"(questions, in order: {', '.join(pk['potential'])})")
    lines.append(f"  explainer field quantum_case -> {case['field']} ({' | '.join(case['values'])}); "
                 f"heading 'Why quantum, honestly' -> '{case['heading']}'")
    lines.append("  result rungs and bet kinds: " + "; ".join(f"{k} {v} -> {bets(pk)[k]}" for k, v in rungs(pk).items()))
    for kind, heads in pk["explainer_headings"].items():
        lines.append(f"  {kind} explainer headings: " + " | ".join(heads))
    lines.append(f"  lab context: {pk['lab_context']}")
    ov = overlay(role, pk) if role else None
    if ov:
        lines.append(f"\nOverlay for {role} ({ov}); it replaces the QML-specific parts of the role file:\n")
        lines.append(ov.read_text(encoding="utf-8").rstrip())
    elif role:
        lines.append(f"No overlay for {role}: apply the role file with the substitutions above, and drop any "
                     "step that only makes sense for quantum methods (readout shots, input loading, hardware fit).")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    p = sub.add_parser("path"); p.add_argument("key")
    p = sub.add_parser("check"); p.add_argument("path", nargs="?")
    p = sub.add_parser("brief"); p.add_argument("role", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        target = Path(a.path) if a.path else locate()
        target = target / "pack.json" if target.is_dir() else target
        validate(json.loads(target.read_text(encoding="utf-8")), str(target))
        print(f"ok: {target}")
        return 0
    pk = load()
    if a.cmd == "brief":
        print(brief(a.role, pk), end="")
        return 0
    if a.cmd == "path":
        print(file(a.key, pk))
        return 0
    print(f"pack {pk['id']} ({pk['title']}) from {pk['_path']}")
    for k, v in rungs(pk).items():
        print(f"  rung {k}: {v} -> {bets(pk)[k]}")
    print(f"  case field: {pk['case']['field']} {pk['case']['values']}")
    for k in pk["files"]:
        f = file(k, pk)
        print(f"  {k}: {f}{'' if f.exists() else '  (none)'}")
    return 0


if __name__ == "__main__":
    main_wrapper(main)
