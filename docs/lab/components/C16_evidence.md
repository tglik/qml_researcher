# Small study execution and review, version 2

This is the file contract for `/qml-study`. The engine handles accounting, replay and
comparison. The investigator and independent auditor are responsible for scientific meaning.

## Upgrade

- New studies use version 2. Read existing releases as historical evidence. Never rewrite
  them to appear verified. Legacy locks cannot be released through the new protocol. Retain
  their original artifacts and use a new candidate or finish on the previous engine version.
- For a legacy narrowed screen, have the screen analyst review its original note. Repeat
  the screen command with the same gates and note, adding `--approved-claim` with the
  complete scientific scope. A new study will stop if the approved text is missing.
- Direct `ledger --value`, self-reported objection outcomes and `post result` are retired.
  The CLI creates ledger rows and publishes the staged result. Downstream readers should use
  `(run, id)` as the metric key. The top-level `outputs/` convention is replaced by
  `runs/<run-id>/outputs/`. Use the ledger's relative file path.
- Work from the repository root with the active pack and output root selected. The examples
  use `WS` as shorthand for `python -m lab.tools.workspace`. Replace SID and agent names with
  the actual values. The author, objector and auditor work in separate contexts.
  The CLI compares supplied identities. It cannot authenticate who wrote a script.

## Plan and pilot

`WS new --from CID --by author-a` creates the draft. Keep the approved scope verbatim in
`plan.json`. Write design rationale, uncertainty procedure, controls, resource limit and
disproof in `STUDY.md`. Below is a minimal example for the machine-readable portion.
The declared seeds can also be integer IDs for deterministic fixtures. The event count
measures opportunities to observe a mechanism, never the number of wins.

```json
{
  "scope": "The approved claim from the generated draft",
  "pilot": [0],
  "validation": [1],
  "evaluation": [2, 3],
  "settings": {"batch": 256, "threshold": 4},
  "claims": {
    "gain": {
      "kind": "contrast", "endpoint": "held-out score", "unit": "points",
      "control": "same update frequency with randomized decisions",
      "reduce": "mean", "atol": 1e-9, "min_events": 1,
      "rule": "Require mean gain above 0.05 and paired lower confidence bound above zero"
    }
  }
}
```

State the unit, planned denominator and uncertainty method for each endpoint. The count and
seed choices above illustrate the interface. Choose adequate sample sizes for real decisions.
Use a separate endpoint for each locked statistic. The built-in reducers are mean, min, max
and sum. Use `identity` for direct values, `contrast` for paired differences (value minus
control) and `exploratory` for post-hoc observations. Min events can be zero for an identity
or exploration. A contrast requires at least one event. For a conditional recovery rate,
record eligibility and recovered counts separately. Give the auditor the raw joint rows.
Complex statistics and intervals require independent calculation and prose review.

Write trusted Python entry points under the study folder. Each invocation gets a fresh working
directory with copies of `code/`, `inputs/`, its resolved `config.json` and an empty
`outputs/`. Use paths relative to that working directory. The engine runs the active
interpreter with `-I -B`. For local helpers explicitly insert the resolved `code/` directory
into the script's module path. Never depend on an old working directory or stale output.
Declare small data snapshots or versioned external data manifests under `inputs/`.

| Command | Script | Additional input |
|---|---|---|
| `WS run SID pilot --by author-a` | `code/pilot.py` | Pilot IDs only, empty validation split |
| `WS run SID evaluate --by author-a` | `code/evaluate.py` | Evaluation and validation IDs |
| `WS objection SID --script objections/test.py --by objector-c` | Specified objection | `raw.json` from the current evaluation |
| `WS run SID replay --by auditor-d` | `code/evaluate.py` | Fresh evaluation without prior results |
| `WS run SID check --by auditor-d` | `audit/check.py` | `raw.json` from the current evaluation |

Pilot and evaluation write `outputs/result.json`. Report the settings actually used by the
driver. Each row needs a finite numeric value and a nonnegative integer event count for
each named claim. A contrast also needs its paired control. For example, an evaluation
under the plan above could return the following data.

```json
{
  "config": {"seeds": [2, 3], "validation": [1], "settings": {"batch": 256, "threshold": 4}},
  "rows": [
    {"seed": 2, "gain": {"value": 3.0, "control": 2.8, "events": 5}},
    {"seed": 3, "gain": {"value": 2.0, "control": 2.1, "events": 3}}
  ]
}
```

The pilot must additionally return `known_answer: true` and `negative_control_detected: true`
as JSON booleans after actually checking those conditions. Save their diagnostics. These are
script assertions whose implementation the auditor must inspect. Test both branches and
check invariants on each update, including initialization. Gather natural activation counts
separately from forced cases. A pilot with insufficient events cannot be locked. A later
evaluation with too few events can only yield inconclusive or invalid for that claim.

Use the announcement, critique and response steps in the workflow. Lock after a successful
pilot. Before the first evaluation attempt, a change to either plan requires a correction,
a new pilot and `WS amend`. A code change also invalidates the pilot. Rerun dependent stages.
Once an evaluation has started, even a failed one, never amend its plan. For an inactive
evaluation, report the inconclusive result and preserve it. Use `WS new --from CID --by author-a
--follow-up SID` for a linked question on the agenda. Mark post-hoc claims exploratory.
A linked confirmation requires evaluation seeds disjoint from all splits of its direct
v2 parent. The investigator must also check other earlier datasets and legacy releases.

## Evidence and decisions

The runner prints an attempt ID. It records source and input hashes, configuration, clock
times, exit status, platform, Python, package versions, Git revisions where available,
output hashes and the parent evaluation. Attempt metadata goes into `runs.jsonl`. Standard
streams, config and outputs stay under `runs/<id>/`. Failures stay visible. A newer failed
attempt cannot silently fall back to a previous success. Use a correction post to explain
a retry. Keep original code revisions in source control for historical reconstruction.

Write all objection scripts before executing them. Adding or editing one changes the objection
source set, so rerun each. Each script writes a result object like this one.

```json
{"claim":"gain","effect":"narrows","reason":"The improvement appears only on one seed."}
```

Effects are upholds, narrows, invalidates or overturns. Respond to adverse effects. If there
is no applicable executable challenge, explain why in `no_objection_reason` in `claims.json`.
The auditor's separate check reads the raw rows, independently recomputes every locked
endpoint and tests a decisive operation against a reference. Its result might be
`{"reference_passed":true,"values":{"gain":0.05}}`. Replay compares individual arm values,
event counts and reductions within the locked absolute tolerance. The check independently
compares reductions. Always inspect whether either script imports the answer.

The author stages `RESULT.md` and a `claims.json` file. Reference the current evaluation ID.

```json
{
  "run": "<evaluation ID>",
  "outcome": "mixed",
  "claims": {
    "gain": {
      "status": "inconclusive",
      "reason": "The paired interval includes zero.",
      "response": "Report the two seeds separately and avoid a population claim."
    }
  }
}
```

A unanimous supported, refuted or null verdict gives that outcome. Other combinations
yield mixed. Observed, inconclusive and invalid are separate claim statuses. An invalidating
objection requires invalid. Exploratory observations cannot count as support or refutation.
A valid null means the planned analysis detected no effect at this power. Equivalence needs
a predeclared margin and its own analysis.

1. Run `WS review SID`. It rechecks the current sources, receipts, measurements, objections
   and decisions. The digest covers the study files except the independent audit and caches.
2. The auditor reconciles the evidence and reviewed result, then fills `AUDIT.md` using
   the audit template and this digest. The checker and replay actor must be this auditor.
3. Run `WS release SID --by author-a --outcome mixed` with the reviewed outcome. It publishes
   the staged text and checks the final state and manifest. Run `WS verify SID` again in a
   clean checkout of the artifacts. Include every listed file in the artifacts commit.
4. For mixed or null v2 results specify `backlog learn SID --disposition keep|close`. A kept
   candidate retains its evidence and can be studied again explicitly. A strike requires a
   refutation. To attach evidence to a sibling tagged later, use `backlog review CID --link`
   with the normal study, effect, explanation and rescore requirements.

## Trust boundary

This is a consistency check for cooperative lab agents. Only run reviewed code. Python
isolation and fresh directories do not sandbox subprocesses, restrict network access or
authenticate measurements. The runner checks declared settings and recorded rows. It cannot
prove scripts used them honestly or that free text is true. The reviewer must still check
data leakage, scientific reasoning, denominators, external input hashes and unpublished
attempts. Keep secrets and private data out of captured logs and the committed bundle.

## Testing the critic and auditor

Run the C19 checks below for four synthetic pairs covering an inactive threshold,
helper-only testing, discovery versus retention, and equivalence. Keep their proposed
labels and judge results separate from the confirmed benchmark. Review each pair for
false alarms as well as missed errors before using it to compare judges.

```sh
python -m lab.tools.judgeeval check --items tests/fixtures/lab/judges/study_checks.jsonl
python -m lab.tools.judgeeval sheet --items tests/fixtures/lab/judges/study_checks.jsonl
```
