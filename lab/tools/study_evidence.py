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
import statistics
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


def claim_seeds(p, name, phase):
    return p["claims"][name].get("seeds", {}).get(phase, p[phase])


def validate_decision(name, c):
    rule = c.get("decision")
    if c["kind"] != "contrast":
        require(rule is None, f"{name}: only a paired contrast takes a decision rule")
        if c["kind"] == "identity":
            require(number(c.get("expected")) and number(c.get("evaluation_atol"))
                    and c["evaluation_atol"] >= 0,
                    f"{name}: identity needs expected and nonnegative evaluation_atol")
        return
    require(isinstance(rule, dict) and rule.get("test") in ("finite", "above", "equivalence"),
            f"{name}: specify a finite, above or equivalence decision")
    if rule["test"] == "equivalence":
        require(number(rule.get("margin")) and rule["margin"] > 0, f"{name}: need a positive margin")
    else:
        require(number(rule.get("threshold")), f"{name}: need a threshold")
    if rule["test"] == "finite":
        require("method" not in rule, f"{name}: finite benchmark takes no interval method")
        return
    require(rule.get("method", "hoeffding") in ("hoeffding", "empirical_bernstein"),
            f"{name}: unknown interval method")
    bounds = rule.get("bounds")
    require(c["reduce"] == "mean" and isinstance(bounds, list) and len(bounds) == 2
            and all(number(x) for x in bounds) and bounds[0] < bounds[1]
            and number(rule.get("alpha")) and 0 < rule["alpha"] < 1,
            f"{name}: interval requires a mean, fixed difference bounds and alpha in (0,1)")


def interval_radius(rule, n, variance=0.0):
    """Minimum possible radius at planning time, realized radius at evaluation."""
    a, b = rule["bounds"]
    if rule.get("method", "hoeffding") == "empirical_bernstein":
        require(n >= 2, "empirical_bernstein needs at least two independent pairs")
        # Maurer & Pontil (2009), Thm 4 on each tail at alpha/2, rescaled from [0,1].
        log_term = math.log(4) - math.log(rule["alpha"])
        return (math.sqrt(2 * variance * log_term / n)
                + 7 * (b - a) * log_term / (3 * (n - 1)))
    return (b - a) * math.sqrt((math.log(2) - math.log(rule["alpha"])) / (2 * n))


def interval_decision(rule, estimate, radius):
    a, b = rule["bounds"]
    lo, hi = max(a, estimate - radius), min(b, estimate + radius)
    if rule["test"] == "equivalence":
        margin = rule["margin"]
        passes, fails = lo > -margin and hi < margin, hi <= -margin or lo >= margin
    else:
        passes, fails = lo > rule["threshold"], hi <= rule["threshold"]
    return {"interval": [lo, hi], "alpha": rule["alpha"], "radius": radius,
            "method": rule.get("method", "hoeffding"),
            "decision": "supported" if passes else "refuted" if fails else "inconclusive"}


def feasibility(p):
    """Report per-endpoint precision before locking, using the actual evaluation split."""
    for name, c in p["claims"].items():
        rule = c.get("decision")
        if not rule or rule["test"] == "finite":
            continue
        n = len(claim_seeds(p, name, "evaluation"))
        method = rule.get("method", "hoeffding")
        radius = interval_radius(rule, n)
        label = "minimum radius" if method == "empirical_bernstein" else "radius"
        print(f"{name}: {method} n={n} {label}={radius:.9g}")
        a, b = rule["bounds"]
        # With clipping, a boundary within the margin can be a better center than zero.
        # At any interior optimum neither tail is clipped, so zero is optimal.
        candidates = (a, b, min(b, max(a, 0)))
        possible = any(interval_decision(rule, x, radius)["decision"] == "supported"
                       for x in candidates)
        if not possible and rule["test"] == "equivalence":
            raise LabError(f"{name}: equivalence impossible at n={n} and margin={rule['margin']}, "
                           "revise the design before evaluation")
        if not possible:
            print(f"{name}: warning, no possible interval can support the above-threshold claim")


def decision_metrics(name, rule, values, estimate):
    if rule["test"] == "finite":
        return {"decision": "supported" if estimate > rule["threshold"] else "refuted"}
    a, b = rule["bounds"]
    require(all(a <= x <= b for x in values), f"{name}: paired difference outside locked bounds")
    variance = 0.0
    if rule.get("method") == "empirical_bernstein":
        require(len(values) >= 2, f"{name}: empirical_bernstein needs at least two independent pairs")
        variance = statistics.variance(values)
    return interval_decision(rule, estimate, interval_radius(rule, len(values), variance))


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
        require(number(c.get("reference")), f"{name}: declare a known numeric fixture answer")
        validate_decision(name, c)
        splits = c.get("seeds", {})
        require(isinstance(splits, dict) and splits.keys() <= {"pilot", "evaluation"},
                f"{name}: specify pilot or evaluation seed subsets")
        for phase, ids in splits.items():
            require(isinstance(ids, list) and ids and all(type(x) is int for x in ids)
                    and len(set(ids)) == len(ids) and set(ids) <= set(p[phase]),
                    f"{name}: {phase} seeds must be a nonempty unique subset of the plan")
    for phase in ("pilot", "evaluation"):
        assigned = {i for name in p["claims"] for i in claim_seeds(p, name, phase)}
        require(assigned == set(p[phase]), f"unassigned {phase} seeds")
    return p


def configuration(p, stage):
    phase = "pilot" if stage == "pilot" else "evaluation"
    cfg = {"seeds": p[phase], "validation": [] if phase == "pilot" else p["validation"],
           "settings": p["settings"]}
    if any("seeds" in c for c in p["claims"].values()):
        cfg["claim_seeds"] = {k: claim_seeds(p, k, phase) for k in p["claims"]}
    return cfg


def check_fixtures(p, result):
    fixtures = result.get("fixtures")
    require(isinstance(fixtures, dict) and fixtures.keys() == p["claims"].keys(),
            "pilot needs measured known-answer and broken fixtures for each claim")
    for name, c in p["claims"].items():
        f = fixtures[name]
        require(isinstance(f, dict) and number(f.get("actual"))
                and abs(f["actual"] - c["reference"]) <= c["atol"], f"{name}: known answer failed")
        require(number(f.get("broken")) and abs(f["broken"] - c["reference"]) > c["atol"],
                f"{name}: negative control was not detected")


def check_independent(p, result, raw):
    compare(p, result.get("values"), score(p, raw, "evaluate"))
    compare(p, result.get("references"), {k: {"value": c["reference"]} for k, c in p["claims"].items()})
    rows = sorted(raw["rows"], key=lambda row: row["seed"])
    counts = {k: [sum(r[k]["events"]) for r in rows if k in r] for k in p["claims"]}
    require(digest(result.get("events")) == digest(counts), "independent event counts differ")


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
        check_fixtures(p, result)
    phase = "pilot" if stage == "pilot" else "evaluation"
    assigned = {k: set(claim_seeds(p, k, phase)) for k in p["claims"]}
    for r in rows:
        require(set(r) - {"seed"} == {k for k, ids in assigned.items() if r["seed"] in ids},
                "row endpoints differ from assigned claim seeds")
    metrics = {}
    for name, c in p["claims"].items():
        values, events = [], 0
        for r in sorted(rows, key=lambda x: x["seed"]):
            if r["seed"] not in assigned[name]:
                continue
            v = r.get(name)
            require(isinstance(v, dict) and number(v.get("value")), f"{name}: missing or nonfinite value")
            flags = v.get("events")
            require(isinstance(flags, list) and all(type(x) is bool for x in flags),
                    f"{name}: expected a boolean trace of event opportunities")
            events += sum(flags)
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
        if stage == "pilot":
            continue
        m = metrics[name]
        if c["kind"] == "contrast":
            m.update(decision_metrics(name, c["decision"], values, value))
        elif c["kind"] == "identity":
            error = max(abs(x - c["expected"]) for x in values)
            m.update(max_error=error, decision="supported" if error <= c["evaluation_atol"] else "refuted")
        else:
            m["decision"] = "observed"
        if events < c["min_events"]:
            m["decision"] = "inconclusive"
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
            if name not in row:
                continue
            a, b = expected[row["seed"]][name], row[name]
            require(a["events"] == b["events"], f"{name}: replay event trace changed")
            for k in (("value", "control") if spec["kind"] == "contrast" else ("value",)):
                require(abs(a[k] - b[k]) <= spec["atol"],
                        f"{name}: replay {k} changed on seed {row['seed']}")


def records(d):
    path = d / "runs.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def started(d):
    return (d / "runs/evaluation-1.json").exists() or any(
        r["stage"] == "evaluate" for r in records(d))


def evaluation_history(d, scope, pilot, *, begin=False):
    """Reserve before spawning, even on a crash. Never select among successful runs."""
    runs = d / "runs"
    require(not runs.is_symlink(), "runs cannot be a symlink")
    history = [r for r in records(d) if r["stage"] == "evaluate"]
    frozen = {"pilot": pilot["id"], "sources": pilot["sources"], "scope": scope}
    for i, r in enumerate(history, 1):
        require(r["sources"] == pilot["sources"] and r["scope"] == scope,
                "evaluation source or scope changed since the first attempt")
        require(obj(runs / f"evaluation-{i}.json") == frozen,
                "evaluation pilot or inputs changed, start a new study")
        if r["ok"] and (begin or i < len(history)):
            raise LabError("already evaluated successfully, use replay or start a new study")
        require(files(runs / r["id"]) == r["files"], "evaluation run files changed")
    marker = runs / f"evaluation-{len(history) + 1}.json"
    interrupted = ("evaluation in progress or interrupted, wait for the active process. "
                   "If interrupted, preserve the attempt and start a new study on a fresh candidate")
    if begin:
        require(STAGES["evaluate"] in pilot["sources"], "missing study script code/evaluate.py")
        try:
            with marker.open("x", encoding="utf-8") as f:
                json.dump(frozen, f, sort_keys=True)
        except FileExistsError:
            raise LabError(interrupted) from None
    else:
        require(not marker.exists(), interrupted)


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
    if stage == "evaluate":
        require(src == obj(d / "runs/evaluation-1.json")["sources"], "evaluation source changed")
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
            check_independent(p, result, obj(result_path(d, parent)))
        else:
            measured = score(p, result, stage)
            if stage == "replay":
                original = obj(result_path(d, parent))
                expected = score(p, original, "evaluate")
                compare(p, {k: v["value"] for k, v in measured.items()}, expected)
                compare_rows(p, original, result)
                for key, metric in expected.items():
                    require(measured[key].get("decision") == metric.get("decision"),
                            f"{key}: replay changed the decision within numeric tolerance")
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
