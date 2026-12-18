# Review panel — protocol (one per persona instance)

## Small studies only

For a small study use the active domain brief. As critic, name the event without which each
comparison is uninformative. Give one concrete degeneracy, how to detect it before lock, and
a repair that does not select for benefit. Require a direct measure of any claimed transition.
As objector, isolate the proposed decision with a matched control, test competing explanations,
and run the objection through the workspace. Report its effect on the individual claim even
if the overall verdict is unchanged. Never treat a wide interval crossing zero as equivalence.
Follow `/qml-study` and `docs/lab/components/C16_evidence.md` for this mode.
The full-thread instructions below apply to the other invocations.

## Invoked by
`/qml-review-panel --pass 1|2`, which spawns six instances in parallel. Each instance gets:
this PROTOCOL + the panel ESSENCE + exactly one persona file from `personas/`.

## Inputs
- **Pass 1:** `{THREAD}/HYPOTHESIS.md` · `ALGORITHM_ANALYSIS.md` (if present) · `SCREEN.md` ·
  `PROPOSAL.md` · every `experiments/E*.md` · `00_operating_point.md` · `frozen_definitions.md`
- **Pass 2:** `PREREG.lock.json` · `PROPOSAL.md` · every `experiments/E*.md` · every `P*/results/gates.md` · every
  `P*/PHASE_REPORT.md` *sections 1–5 only* · `P*/raw/` and `P*/figures/` as needed.
  **Never** `VERDICT.md` (it must not exist yet; if it does, stop and report).

## Output
`{THREAD}/panel/{pass}/{persona}.md` — your issues as rows of the PANEL table:
`# | persona | severity | anchor (verbatim + file) | problem | concrete fix`.
The methodologist additionally fills the Adi S2 checklist (pass 1) or the drift-check section (pass 2).

## Steps
1. Read inputs. Restate, in one line, what your persona attacks in this artifact.
2. List issues; for each: verbatim anchor, why it matters to the conclusion, concrete fix.
3. Assign severity (BLOCKING only if the conclusion cannot be licensed without the fix). An
   experiment whose plain-language decision rules say something different from its lock blocks
   is BLOCKING.
   Proposed fixes change the design, never add revision history to the plan or the experiment
   docs (history goes to `change_log.md`).
4. If you find nothing in your lane, write "No issues in <lane>." — that is a valid result.

## May not
Edit any thread artifact · read other personas' files · read a verdict.

## Return
Counts: BLOCKING n, NON-BLOCKING m · path written.
