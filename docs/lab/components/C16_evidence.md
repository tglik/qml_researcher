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
      "reference": 0.25,
      "rule": "Require the lower bound on mean gain to exceed 0.05",
      "decision": {"test": "above", "bounds": [-1, 1], "threshold": 0.05, "alpha": 0.05}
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
Use a numeric `reference` for each claim. It is the expected result of a small,
deterministic example specified in the readable plan and available under `inputs/`.
Do not include the answer in driver inputs.

For `identity`, also declare `"expected": 0.0, "evaluation_atol": 1e-8` (example
for a residual). Every assigned evaluation value must lie within this absolute tolerance
of the target. The ledger records the maximum absolute error, so cancellation in a mean
cannot hide a failed identity. The pilot `reference` and replay `atol` serve separate
purposes. An exploratory endpoint yields `observed` when its event floor is met.

For multiple experiments set `seeds` inside a claim, for example
`{"pilot":[0],"evaluation":[2]}`. Each list must be a unique, nonempty subset of the
corresponding global split. Omitted lists use the full split. Cover every global seed
at least once. Overlap between claims in one split is allowed. If any claim sets
`seeds`, the runtime config includes `claim_seeds` mapping every claim to its IDs for
that stage. The shared entry point can dispatch different experiments to separate helpers.
For each seed emit exactly the assigned claims. Put ancillary diagnostics in separate files.

### Decisions for paired contrasts

Every contrast needs a machine-readable `decision`. Omit it for identities and
exploratory endpoints. The auditor still reviews their interpretation. Choose a rule
before seeing the evaluation data.

- For a fixed, exhaustively enumerated benchmark use `{"test":"finite","threshold":2}`.
  The chosen reduction must strictly exceed the threshold for support. At or below the
  threshold refutes that finite claim. No population inference follows.
- For independent bounded paired differences, `above` uses the arithmetic mean. Lock the
  theoretical lower and upper bounds on each difference and a two-sided `alpha` in (0,1).
  The default method `hoeffding` uses the radius
  `(upper - lower) * sqrt(log(2/alpha) / (2*n))` clipped to the possible mean range.
  A lower endpoint above the threshold supports the claim. An upper endpoint at or
  below it refutes it. An interval straddling the threshold requires `inconclusive`.
- For equivalence replace the decision above with, for example,
  `{"test":"equivalence","bounds":[-1,1],"margin":0.1,"alpha":0.05}`.
  Support requires the whole interval strictly within the symmetric margin. An interval
  wholly outside the margin refutes equivalence. Otherwise report inconclusive.
- For independent, identically distributed bounded differences, either interval rule can
  instead declare `"method": "empirical_bernstein"` in `decision`. Lock the method before
  evaluation. Never select the smaller interval after seeing the results. For sample
  variance `s²` with denominator `n-1`, range width `w`, and `L = log(4/alpha)`, the radius
  is `sqrt(2*s²*L/n) + 7*w*L/(3*(n-1))`. This applies
  [Maurer and Pontil, Theorem 4](https://arxiv.org/pdf/0907.3740#page=2) to both tails
  with half the error budget each. It requires at least two pairs. It can help when
  variance is small and can give a wider interval for noisy data.
- Both methods clip endpoints to the declared range. The engine rejects out-of-range
  paired differences. The auditor must check independence, the bounds, the scientific
  unit and multiplicity. Use separate studies or exploratory reporting for other designs.

### Check feasibility before the pilot

Run `WS feasibility SID` after filling the plan. Lock and amendment repeat this check
using the actual seed count for each claim. The CLI reports the Hoeffding radius or
the minimum possible empirical Bernstein radius (zero variance). The ledger records
the realized method, radius and interval. A feasibility check cannot predict power.

For bounds of [-1, 1], alpha 0.05 and an equivalence margin of 0.1, the default method
needs at least 738 pairs even at a mean of zero. Lock rejects a design if no possible
clipped interval can fit strictly inside the margin. It accounts for asymmetric physical
bounds which may already place one endpoint inside the margin. An impossible positive
`above` result prints a warning because a falsification-only design may be intentional.
The two-seed example above illustrates this warning. Revisit the study budget and
scientific question before spending compute. Never widen a margin to obtain support.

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
driver. Each assigned claim needs a finite numeric value and a boolean `events` array,
one entry per opportunity in execution order. The runner sums the true entries.
Use an empty array for zero opportunities. A contrast also needs its paired control. For example, an evaluation
under the plan above could return the following data.

```json
{
  "config": {"seeds": [2, 3], "validation": [1], "settings": {"batch": 256, "threshold": 4}},
  "rows": [
    {"seed": 2, "gain": {"value": 3.0, "control": 2.8, "events": [true, false, true]}},
    {"seed": 3, "gain": {"value": 2.0, "control": 2.1, "events": [false, true]}}
  ]
}
```

The pilot must also return `"fixtures":{"gain":{"actual":0.25,"broken":0.75}}` in
the same result object. Run the actual driver and a deliberately corrupted variant on the
declared case. The first measurement must match the planned reference within `atol` and
the second must fall outside it. Retain diagnostics and inspect the code that produced
both. Never count forced activations toward the natural pilot event floor. A pilot with
insufficient events cannot lock. Too few events in evaluation makes the claim inconclusive unless a verified objection invalidates it.

Use the announcement, critique and response steps in the workflow. Lock after a successful
pilot. Before the first evaluation attempt, a change to either plan requires a correction,
a new pilot and `WS amend`. A code change also invalidates the pilot. Rerun dependent stages.
The runner reserves `runs/evaluation-N.json` before launching a process. From that
point both plans, the pilot, code and inputs are frozen, including after a failed attempt.
Retry a recorded failure with identical sources and inputs only. After a success use
replay. An interrupted reservation with no receipt blocks the study. Preserve it and
use a fresh agenda candidate with a recorded link to the failed attempt. Keep the original
locked record intact. For an inactive
evaluation, report the inconclusive result and preserve it. Use `WS new --from CID --by author-a
--follow-up SID` for a linked question on the agenda. Mark post-hoc claims exploratory.
A linked confirmation requires evaluation seeds disjoint from all splits of its direct
v2 parent. The investigator must also check other earlier datasets and legacy releases.

## Evidence and decisions

The runner prints an attempt ID. It records source and input hashes, configuration, clock
times, exit status, platform, Python, package versions, Git revisions where available,
output hashes and the parent evaluation. Attempt metadata goes into `runs.jsonl`. Standard
streams, config and outputs stay under `runs/<id>/`. Failures stay visible. Review rejects multiple
successful evaluations, changed inputs and missing or incomplete attempt records. Use a correction post to explain
a retry. Keep original code revisions in source control for historical reconstruction.

Write all objection scripts before executing them. Adding or editing one changes the objection
source set, so rerun each. Each script writes a result object like this one.

```json
{"claim":"gain","effect":"narrows","reason":"The improvement appears only on one seed."}
```

The ledger keeps the original computed decision. A reason alone cannot change it.
Review verifies each executed objection against its current script, run and evaluation
before deriving the claim status. Include a response to every adverse effect.

| Verified effect on this claim | Required status and evidence in the claim |
| --- | --- |
| `overturns` | `invalid` and `objection_run` set to the overturning run ID |
| `invalidates` | `invalid` and `objection_run` set to the invalidating run ID |
| `narrows` | `inconclusive` and `objection_run` set to the narrowing run ID |
| `upholds` or no objection | Keep the computed decision and omit `objection_run` |

Use the first applicable row for each claim. An overturning test defeats the original
conclusion without proving its opposite. Preserve the measurement in the ledger and
mark the claim invalid. A sole overturned claim yields an inconclusive study and no
backlog strike. Use a fresh study to test a replacement hypothesis.
When no executable challenge applies, explain why in `no_objection_reason`
in `claims.json`. The example below assumes the narrowing objection above ran successfully.
Replace both run IDs with the ones printed by the CLI.

The auditor's separate check reads the raw rows, independently recomputes every locked
endpoint and tests a decisive operation against a reference. Its result might be
`{"references":{"gain":0.25},"values":{"gain":0.05},"events":{"gain":[2,1]}}`.
Compute the fixture reference independently from the fixture inputs. Derive counts for
each assigned seed in increasing order from underlying observations or an independent
reconstruction of the event condition. Replaying the driver checks both arm values
within tolerance and the entire ordered boolean trace exactly. Repeating incorrect
instrumentation can still reproduce the wrong trace. The auditor must inspect this code
and check that the independent implementation cannot import or copy the answer.

The author stages `RESULT.md` and a `claims.json` file. Reference the current evaluation ID.

```json
{
  "run": "<evaluation ID>",
  "outcome": "inconclusive",
  "claims": {
    "gain": {
      "status": "inconclusive",
      "reason": "The paired interval includes zero.",
      "objection_run": "<current narrowing run ID>",
      "response": "Report the two seeds separately and avoid a population claim."
    }
  }
}
```

Validate and report every endpoint. Exclude all endpoints declared `exploratory` from
the overall outcome, including narrowed or invalid ones. A refuted confirmatory claim
plus an observation remains refuted. An exploratory-only study is inconclusive.

For the remaining claims, unanimous support or refutation gives that outcome. Without
either the study is inconclusive. Other combinations yield mixed. Retain invalid
confirmatory claims in this calculation so that a surviving endpoint alone cannot
earn support or trigger a strike for a partially invalid study. Historical null
verdicts remain readable.

1. Run `WS review SID`. It rechecks the current sources, receipts, measurements, objections
   and decisions. The digest covers the study files except the independent audit and caches.
2. The auditor reconciles the evidence and reviewed result, then fills `AUDIT.md` using
   the audit template and this digest. The checker and replay actor must be this auditor, distinct from the author and critics.
3. Run `WS release SID --by author-a --outcome inconclusive` with the reviewed outcome. It publishes
   the staged text and checks the final state and manifest. Run `WS verify SID` again in a
   clean checkout of the artifacts. Commit all required files, including run reservations.
4. For mixed, null or inconclusive v2 results specify `backlog learn SID --disposition keep|close`. A kept
   candidate retains its evidence and can be studied again explicitly. A strike requires a
   refutation. To attach evidence to a sibling tagged later, use `backlog review CID --link`
   with the normal study, effect, explanation and rescore requirements.

## Large supplementary files

Write optional figures, diagnostics or checkpoints under `outputs/attachments/` only.
Keep every input and result needed to reconstruct a claim in the verified core.
At release all files must be present. The state and bundle manifest record each attachment
path and SHA-256. Archive large attachments separately before omitting them from Git.
Record their retrieval location in the reviewed result. An ordinary `WS verify SID` checks
the core, reports missing attachments as unverified and rejects changed files, including
present attachments. Restore the attachments at the recorded paths and run
`WS verify SID --require-attachments` for full verification. Backlog learning verifies
the core and any present attachments. The tool does not upload or retrieve files.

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
