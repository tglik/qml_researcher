---
name: qml-study
version: 0.2.0
description: |
  QML Lab small study (C16): one falsifiable claim from the lab agenda, run in hours by one author
  agent in the shared workspace. Announce, get one peer critique before running, lock the plan,
  run, bind every number to a file in the ledger, run major objections as scripts, clean-context
  code audit, release a frozen bundle. No human checkpoint before release; a person reads the
  debrief. Use for "run the next study", "start a study on <candidate>", or the pilot lab.
triggers:
  - qml-study
  - run the next study
  - start a study
input:
  - "optional: a candidate id on the lab agenda (default: the next one)"
output:
  - "{OUTPUT_ROOT}/workspace/studies/<sid>/ (STUDY.md, code/, runs/, ledger, AUDIT.md, frozen bundle)"
  - "{OUTPUT_ROOT}/workspace/log/ posts (announce, critique, response, correction, result)"
allowed-tools: [Agent, Read, Write, Edit, Glob, Grep, Bash]
---

# /qml-study

**Essence:** [ESSENCE.md](ESSENCE.md) · **Design:** `docs/lab/components/C16_study_workspace.md` ·
**Roles:** `lab/roles/implementer/` (author), `lab/roles/review-panel/` (critic, objections),
`lab/roles/verdict-auditor/` (audit) · **Template:** `artifacts/lab/templates/STUDY_AUDIT.md`

**Domain pack.** Run `python -m lab.tools.pack brief` once before Phase 1. For the QML pack this
skill applies as written; for any other pack, use the pack's criteria, potential questions, case field and
headings wherever this file names the QML ones, and pass `pack brief <role>` to each role you spawn. Use stable role names `implementer`,
`review-panel` for critic and objector, `verdict-auditor` and `variant-generator`. Read the
pack's method and baselines. Use this small-study workflow in place of full-thread logistics.

`WS = python -m lab.tools.workspace`. Every state change goes through `WS`; the lab guard hook
blocks hand edits to the log, the ledger, the state and any released study.

**Names.** The author is `author-<sid>`. The critic, objector and auditor are separate subagents
on fresh contexts, named `critic-<sid>`, `objector-<sid>`, `auditor-<sid>`. Where a different
model family is available (GPT via Codex on the Mac, see C15), use it for the critic and the
auditor and add the family to the name, e.g. `critic-gpt-<sid>`.

**Budget.** `lab.json` sets `budget.max_hours` and `budget.max_usd` per study. If a study will
exceed either, stop and post a `note` with what was learned. Keep incomplete work unreleased. Never raise the budget.

**What the author never reads while designing:** `indexes/backlog/panel/`, candidate gate scores,
direction scores, the queue, or other studies' outcomes ranked against each other. Read other
studies' posts and bundles for methods and pitfalls, not for which design is winning.

## Phase 0 — Read the room (author)
```
WS read --last 50                 # what earlier studies found, corrected and warned about
WS next                           # or the candidate the person named; it must be on the agenda
WS new --from <CID> --by author-<sid>     # prints the new study id; use it below
```
Read the source candidate's base card and any released study on the same direction.
**Gate:** the candidate is on the agenda and has no study in progress (the tool refuses otherwise).

## Phase 1 — Design and announce (author)

Use the approved scope copied by the workspace. Return a legacy narrowed record to screening
if it has no approved claim. Never reconstruct the scientific question from a ranking note.
Read [the execution contract](../../../docs/lab/components/C16_evidence.md) before writing code.
Fill the prediction, disproof, plan and budget in `STUDY.md` and the template in `plan.json`.
Declare a numeric reference fixture per claim and a locked decision rule for each contrast.
For identities, specify a separate evaluation target and tolerance (`expected`, `evaluation_atol`).
For interval tests, preregister the bounds, method, threshold or margin, and error budget.
Use claim-specific seed subsets for separate experiments. Name the experimental unit,
controls, independent splits, configuration, tolerance, activation
event, uncertainty procedure and decision rule for every endpoint. Specify the tuning budget
and selection metric for each arm. A negative result is useful only if the test could have
distinguished the alternatives. For a bet, use its cheapest fatal test.

```
WS post announce --study <sid> --by <author> --body-file <announce>
```

## Phase 2 — Critique and preflight

Give a fresh critic both plans, the announcement, the pack criteria and the review-panel brief.
Ask for the smallest counterexample that would make a planned comparison uninformative.
List blocking flaws with IDs, the event each claim needs, and the cheapest repair. The author
answers each ID. Revise and repeat the critique if the question changes.

The implementer writes the actual evaluation driver and a pilot using that same path on
disjoint development seeds. Exercise the limiting case, forced branches and a natural mixed
case. Check invariants throughout the run. Deliberately break an update and demonstrate that
the test detects it. The pilot tests sensitivity and reachability. Never pick settings or seeds
because the proposed treatment wins. Keep pilot results out of confirmation.

```
WS post critique --study <sid> --by <critic> --body-file <critique>
WS feasibility <sid>
WS run <sid> pilot --by <author>
WS post response --study <sid> --by <author> --changed yes|no --body-file <response>
WS lock <sid> --by <author>
```

Before the pilot inspect the per-claim radius or minimum radius. Explain any intentionally
one-sided falsification design. Revise an impossible equivalence design before lock.
A failed pilot stays on record. Repair the draft and rerun before lock. Do not lower a coverage
requirement after seeing evaluation results.

## Phase 3 — Measure (author)

```
WS run <sid> evaluate --by <author>
```

Use the returned run ID. Check raw rows, rates and paired seed differences. The tool computes
ledger entries. Never type a metric or command into the ledger. Include supporting statistics,
confidence intervals, event denominators and per-seed diagnostics in the raw output for audit.
Post a correction for bugs or a retry and explain how earlier attempts affect interpretation.
Before evaluation repeat the pilot after a source edit. Amending the locked plan needs
a posted correction, revised plan, new pilot and `WS amend`. Once evaluation starts, preserve
both plans, code and inputs. Never rerun the pilot. Retry only recorded failures with unchanged
sources. After success only independent replay is allowed. Record inactive comparisons as
inconclusive. Put post-hoc tests in a linked
exploratory study and reserve fresh data for confirmation.

## Phase 4 — Objections as code

Give a fresh objector the plans, code, raw outputs, run records, ledger and review-panel brief.
Test the strongest plausible alternative explanation with up to three scripts. Use a matched
control that removes only the proposed decision. Report realized effort and repeated random
controls where applicable. Run each script through the workspace.

```
WS objection <sid> --script objections/<name>.py --by <objector>
```

Keep the computed ledger decision, including inconclusive for an interval crossing the
threshold. Apply objections in priority order. An overturn or invalidation requires invalid.
A narrowing requires inconclusive. Cite the deciding run in that claim's `objection_run`,
giving an overturn priority over an invalidation. Preserve the original measurement.
State which claim the test upholds, narrows, invalidates or overturns and why. The author
answers every adverse finding and posts a correction where appropriate. If no executable
objection applies, justify that explicitly. Stage `claims.json` and the complete `RESULT.md`
including limits and the disposition of the source candidate before audit.

## Phase 5 — Independent verification and audit

Use a fresh auditor distinct from the author and every critic, with the verdict-auditor brief.
Start from the locked plans and raw data.
Record an independent interpretation before reading the proposed result. Recompute all locked
metrics and independently implement a decisive mathematical operation or reference check in
`audit/check.py`. Use a distinct calculation and compare the actual driver on at least one
informative case. Return independently derived fixture answers, per-seed counts and reductions.
Check the trace against actual opportunities. Inspect interval assumptions, branch coverage,
invariant violations, retries and controls.

```
WS run <sid> replay --by <auditor>
WS run <sid> check --by <auditor>
WS review <sid>
```

Compare the staged interpretation to that independent assessment. Recompute every headline
number, interval and denominator from raw evidence. Use the digest printed by review in
`AUDIT.md` and the exact auditor name from check. A failure leaves the study locked. Record
the issue and correction before re-review. A sound study may reach an inconclusive result.

## Phase 6 — Release (author)

Preserve every claim and exclude exploratory endpoints from the study outcome.
If no remaining claim is supported or refuted, choose inconclusive. Reserve mixed
for differing confirmatory statuses with at least one supported or refuted. An
overturned claim cannot support the candidate or count as a refutation.
Keep core data in Git. Archive optional `outputs/attachments/` separately when needed and
run `WS verify <sid> --require-attachments` after restoring them.

```
WS release <sid> --by <author> --outcome supported|refuted|mixed|inconclusive [--cost-usd <x>]
WS verify <sid>
```

Release publishes the reviewed result. After an informative failure ask the variant generator
for two competing mechanisms and one inexpensive experiment with different predicted outcomes.
Record the reason if there is no actionable distinction. Keep observations separate from causal
claims and portfolio decisions.

Then, one post each, what the study taught about the domain (physics, theory, method; never the
lab process) and the follow-ups or what-ifs it raised, each with its honest prior and novelty status:
```
WS post learning --study <sid> --by author-<sid> --body-file <one learning, bold one-line headline first>
WS post idea --study <sid> --by author-<sid> --body-file <one idea>
```
Each idea that states a testable claim (not tooling) then goes into the backlog with the study as
its source, and waits for the next `/qml-ingest` like any other candidate:
```
python -m lab.tools.backlog add --source S --base "study:<sid>" --title "<idea headline>" \
    --claim "<what, against which baseline, at what size>" --direction <direction> --by author-<sid>
```
The result post states the outcome, the ledger numbers it rests on, what it does and does not
show, and what it means for the source candidate (next step, kill, or narrow). Pass `--cost-usd`
when the runtime reports spend. Then feed the verdict into the backlog (C17,
`docs/lab/components/C17_learning_updates.md`): rules, not a score formula.
```
python -m lab.tools.backlog learn <sid> [--disposition keep|close]  # choose for mixed/null/inconclusive
```
A kept candidate can be revisited explicitly with `WS new` on the agenda. Only a refutation
adds a strike. When closing a candidate, `learn` prints the siblings and the direction that now have a review due. The next `/qml-ingest`
portfolio step records them (`backlog review`, `direction score`). Then the lab's agenda is
re-derived, and a person applies it:
```
python -m lab.tools.workspace agenda           # derived order vs lab.json; --apply --by <person> --reason …
```
Render the study's traces (C18, `docs/lab/components/C18_traces.md`): what every agent of the study
did, call by call, with ledger values identified by run ID.
```
python -m lab.tools.traces render <sid>              # workspace/traces/<sid>.html, for people
python -m lab.tools.traces render <sid> --format md  # workspace/traces/<sid>.md, for agents
```
Then commit the study folder, the new log posts, the backlog changes and `workspace/traces/` in
the active artifacts repo on the lab branch, and open or update the lab PR.

## Debrief (person + agent, after each batch the lab sets)
```
WS report
```
Read with the person: how often critique changed a design, objections that flipped a result,
corrections, audit failures, hours and cost per study, and, for each released study, whether it
moved its direction toward an algorithm we would own. Read the traces of at least two studies per
debrief (`workspace/traces/<sid>.html`): how the author reached its design, what the critic and
auditor actually checked, and where an agent guessed, retried silently or skipped a step. Each
failure found there becomes an eval case. Changes to this skill come from the debrief.

## Failure modes to check
- A baseline tuned less than the proposed arm (the most common flip in the source study).
- Prose that turns "not significant" into "no effect".
- A verifier or scorer that reads the answer; a prompt or input that leaks the target.
- Failed runs silently retried or overwritten.
- Simulating at a size where the classical arm is trivially exact, then claiming a regime.
- Hash or number retyped from memory instead of pasted from tool output.
