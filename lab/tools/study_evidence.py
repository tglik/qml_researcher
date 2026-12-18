"""Execution records for small studies. This is a reproducibility check, not a sandbox.

Run only reviewed, trusted study code. A fresh working directory prevents accidental
reuse of stale outputs. Claims about what code actually computes need independent review.
"""
from __future__ import annotations

import datetime as dt
from importlib import metadata
import json
import math
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid

from .common import LabError, git, read_json, sha256_file, sha256_text, write_json

STAGES = {"pilot": "code/pilot.py", "evaluate": "code/evaluate.py",
          "replay": "code/evaluate.py", "check": "audit/check.py"}
VERDICTS = ("supported", "refuted", "null", "inconclusive", "invalid", "observed")
EFFECTS = ("upholds", "narrows", "invalidates", "overturns")
REDUCERS = {"mean": lambda xs: math.fsum(xs) / len(xs), "min": min, "max": max, "sum": math.fsum}


def require(condition, message):
    if not condition:
        raise LabError(message)


def obj(path: Path) -> dict:
    try:
        data = read_json(path)
    except (ValueError, OSError) as e:
        raise LabError(f"cannot read {path.name}: {e}") from e
    require(isinstance(data, dict), f"{path.name} must be a JSON object")
    return data


def number(x):
    return type(x) is int or type(x) is float and math.isfinite(x)


def words(s):
    return isinstance(s, str) and s.strip() and not s.strip().startswith("<")


def digest(data):
    try:
        return sha256_text(json.dumps(data, sort_keys=True, allow_nan=False))
    except ValueError as exc:
        raise LabError("nonfinite data in study configuration") from exc


def files(root: Path) -> dict:
    """Relative paths only. Reject links before copying or hashing study inputs."""
    require(not root.is_symlink(), f"symlink not allowed: {root}")
    result = {}
    for p in sorted(root.rglob("*")):
        require(not p.is_symlink(), f"symlink not allowed: {p}")
        if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
            continue
        if p.is_file():
            result[p.relative_to(root).as_posix()] = sha256_file(p)
    return result


def sources(d, stage):
    dirs = ["code", "inputs"]
    if stage in ("check", "objection"):
        dirs.append("audit" if stage == "check" else "objections")
    return {f"{folder}/{p}": h for folder in dirs for p, h in files(d / folder).items()}


def plan(d: Path) -> dict:
    p = obj(d / "plan.json")
    used = set()
    for key in ("pilot", "validation", "evaluation"):
        seeds = p.get(key)
        require(isinstance(seeds, list) and all(type(i) is int for i in seeds)
                and (seeds or key == "validation"), f"declare {key} seeds, or fixture IDs")
        require(len(set(seeds)) == len(seeds) and not used.intersection(seeds),
                "pilot, validation and evaluation seeds must be unique and disjoint")
        used.update(seeds)
    require(isinstance(p.get("settings"), dict) and p["settings"], "declare runtime settings")
    require(isinstance(p.get("claims"), dict) and p["claims"], "declare at least one claim")
    for name, c in p["claims"].items():
        require(name != "seed", "seed is reserved")
        require(re.fullmatch(r"[A-Za-z0-9_.-]+", name) and isinstance(c, dict), "invalid claim")
        require(all(words(c.get(k)) for k in ("endpoint", "unit", "rule", "control")),
                f"{name}: specify endpoint, unit, disproof rule and control")
        require(c.get("reduce") in REDUCERS and c.get("kind") in ("identity", "contrast", "exploratory"),
                f"{name}: specify reduction and claim kind")
        require(type(c.get("min_events")) is int and c["min_events"] >= int(c["kind"] == "contrast"),
                f"{name}: contrast needs a positive min_events threshold")
        require(number(c.get("atol")) and c["atol"] >= 0, f"{name}: set an absolute tolerance")
    return p


def configuration(p, stage):
    return {"seeds": p["pilot" if stage == "pilot" else "evaluation"],
            "validation": [] if stage == "pilot" else p["validation"], "settings": p["settings"]}


def score(p, result, stage):
    """Reduce every locked endpoint from raw per-seed rows. Contrast = arm minus control."""
    cfg = configuration(p, stage)
    require(digest(result.get("config")) == digest(cfg), "resolved configuration differs from plan")
    rows = result.get("rows")
    require(isinstance(rows, list) and all(isinstance(r, dict) and type(r.get("seed")) is int
                                           for r in rows)
            and sorted(r["seed"] for r in rows) == sorted(cfg["seeds"]),
            "need exactly one row per planned seed")
    if stage == "pilot":
        for key in ("known_answer", "negative_control_detected"):
            require(result.get(key) is True, f"preflight failed: {key}")
    metrics = {}
    for name, c in p["claims"].items():
        values, events = [], 0
        for r in sorted(rows, key=lambda x: x["seed"]):
            v = r.get(name)
            require(isinstance(v, dict) and number(v.get("value")), f"{name}: missing or nonfinite value")
            count = v.get("events")
            require(type(count) is int and count >= 0, f"{name}: expected an event count")
            events += count
            value = v["value"]
            if c["kind"] == "contrast":
                require(number(v.get("control")), f"{name}: missing paired control")
                value -= v["control"]
            values.append(value)
        value = REDUCERS[c["reduce"]](values)
        require(number(value), f"{name}: nonfinite aggregate")
        if stage == "pilot":
            require(events >= c["min_events"], f"{name}: uninformative pilot, insufficient events")
        metrics[name] = {"value": value, "events": events, "n": len(values), "unit": c["unit"]}
    return metrics


def compare(p, measured, expected):
    require(isinstance(measured, dict) and measured.keys() == expected.keys(),
            "verification must cover every locked metric")
    for name, m in expected.items():
        require(number(measured[name]) and abs(measured[name] - m["value"]) <= p["claims"][name]["atol"],
                f"{name}: independent value outside locked tolerance")


def compare_rows(p, first, replay):
    """Averages can agree even when two seeds were swapped or arm values drifted."""
    expected = {row["seed"]: row for row in first["rows"]}
    for row in replay["rows"]:
        for name, spec in p["claims"].items():
            a, b = expected[row["seed"]][name], row[name]
            require(a["events"] == b["events"], f"{name}: replay event counts changed")
            for k in (("value", "control") if spec["kind"] == "contrast" else ("value",)):
                require(abs(a[k] - b[k]) <= spec["atol"],
                        f"{name}: replay {k} changed on seed {row['seed']}")


def records(d):
    path = d / "runs.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def record(d, stage, scope, parent=None):
    matches = [r for r in records(d) if r["stage"] == stage]
    require(matches, f"need a successful {stage} run")
    r = matches[-1]
    require(r["ok"] and r["scope"] == scope and r["parent"] == parent,
            f"failed or stale {stage} run, rerun it")
    require(r["sources"] == sources(d, stage), f"{stage} source or input changed")
    require(r["files"] == files(d / "runs" / r["id"]), f"{stage} run files changed")
    return r


def result_path(d, run):
    return d / "runs" / run["id"] / "outputs" / "result.json"


def timestamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def execute(d, stage, by, scope, *, parent=None, script=None):
    """Stage inputs, capture the attempt, then validate outputs even on a zero exit."""
    p = plan(d)
    entry = script or STAGES[stage]
    src = sources(d, stage)
    require(entry in src, f"missing study script {entry}")
    rid = uuid.uuid4().hex
    require(not (d / "runs").is_symlink(), "runs cannot be a symlink")
    root = d / "runs" / rid
    root.mkdir(parents=True)
    command = [sys.executable, "-I", "-B", entry]
    rec = dict(id=rid, entry=entry, stage=stage, scope=scope, by=by, started=timestamp(), sources=src,
               parent=parent["id"] if parent else None, command=shlex.join(command),
               artifacts_git=git(d, "rev-parse", "HEAD"), python=sys.version, platform=platform.platform(),
               engine_git=git(Path(__file__).parent, "rev-parse", "HEAD"),
               runner_sha256=sha256_file(Path(__file__)),
               packages={dist.name: dist.version for dist in metadata.distributions() if dist.name},
               ok=False, exit_code=None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for file in src:
                (work / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(d / file, work / file)
            require(sources(work, stage) == src, "source changed while staging")
            write_json(root / "config.json", configuration(p, stage))
            shutil.copyfile(root / "config.json", work / "config.json")
            if stage in ("check", "objection"):
                shutil.copyfile(result_path(d, parent), work / "raw.json")
            (work / "outputs").mkdir()
            with (root / "stdout.txt").open("wb") as out, (root / "stderr.txt").open("wb") as err:
                rec["exit_code"] = subprocess.run(command, cwd=work, stdout=out, stderr=err,
                                                  stdin=subprocess.DEVNULL).returncode
            files(work / "outputs")  # reject links before copying
            shutil.copytree(work / "outputs", root / "outputs", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            require(rec["exit_code"] == 0, f"{stage} exited {rec['exit_code']}")
            require(src == sources(work, stage) == sources(d, stage), "source changed during execution")
        result = obj(result_path(d, rec))
        if stage == "objection":
            require(result.get("effect") in EFFECTS and result.get("claim") in p["claims"]
                    and words(result.get("reason")), "objection must return claim, effect and reason")
        elif stage == "check":
            require(result.get("reference_passed") is True, "independent reference check failed")
            compare(p, result.get("values"), score(p, obj(result_path(d, parent)), "evaluate"))
        else:
            measured = score(p, result, stage)
            if stage == "replay":
                original = obj(result_path(d, parent))
                expected = score(p, original, "evaluate")
                compare(p, {k: v["value"] for k, v in measured.items()}, expected)
                compare_rows(p, original, result)
        rec["ok"] = True
    except (LabError, OSError, ValueError, OverflowError) as e:
        rec["error"] = str(e)
        raise LabError(f"run {rid} failed: {e}") from e
    finally:
        rec.update(finished=timestamp(), files=files(root))
        with (d / "runs.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


def ledger(d, p, run):
    path = result_path(d, run)
    metrics = score(p, obj(path), "evaluate")
    return [{"id": k, **v, "run": run["id"], "file": path.relative_to(d).as_posix(),
             "sha256": sha256_file(path), "command": run["command"], "at": run["finished"]}
            for k, v in metrics.items()]
