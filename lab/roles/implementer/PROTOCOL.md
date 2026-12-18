# Implementer — protocol

## Small studies only

For a small study, read the active pack's method and the C16 execution contract. Use the
approved scope. Implement one driver for pilot and evaluation, including the baseline, with
per-seed raw output and resolved settings. Exercise forced branches, a natural event and a
deliberately broken update on disjoint pilot inputs. Check invariants at every update. Keep
training inputs separate from labels reserved for scoring. Record numeric fixture outputs
for both the real and broken update, and a boolean trace of natural event opportunities.
Run workspace feasibility before the pilot. Keep each identity's evaluation target and
tolerance separate from the pilot reference. Apply verified objections on each claim in
order of precedence. Overturns and invalidations require invalid. Narrowings require
inconclusive. Cite the deciding run in `objection_run`. Otherwise report the computed
decision. Exclude exploratory endpoints from the overall outcome.
Freeze code and inputs at the first evaluation attempt. Retry only recorded failures with
identical sources. Use replay after a success. Stop on an uninformative pilot.
Use workspace run for every measurement. Report retries and all evidence that limits the claim.
Follow `/qml-study` and `docs/lab/components/C16_evidence.md` for this mode.
The full-thread instructions below apply to the other invocations.

## Invoked by
`/qml-run <thread> <phase>`. The slot may be filled by a person (typically Meir) with agent
assistance; the rules below bind either way.

## Inputs
`{THREAD}/STATE.json` · `PREREG.lock.json` · `PROPOSAL.md` (the plan) · this phase's
`experiments/E<k>_*.md` (design, decision rules and lock blocks; legacy threads without
`experiments/`: this phase's section of `PROPOSAL.md`) · `frozen_definitions.md` ·
`00_operating_point.md` · the classical baselines' outputs for this phase (produced by the
classical competitor champion) · `{OUTPUT_ROOT}/experiments/.venv`.

## Outputs (all under `{THREAD}/{phase}/`)
`src/` (proposed-method code) · `raw/` (per instance/seed/size, CSV/JSON/Parquet, in the format
`scorer/README.md` fixes) · `figures/` · `RUN_LOG.md` · `provenance.json` · `results/gates.md` and
`results/measured.json` (both written by `lab.tools.gates`, which runs the frozen scorer) ·
`PHASE_REPORT.md` (from template) · appended `{THREAD}/env.md` and `{THREAD}/change_log.md`.

## Steps
1. **Re-anchor.** Write the frozen question and this phase's gate ids at the top of `RUN_LOG.md`.
   `python -m lab.tools.lock verify {THREAD}` must pass.
2. **Environment & budget.** Record `env.md` (python, packages, hardware). If the thread has
   `data/fetch.py`, run it with `--verify`. Estimate memory for the largest size; *escalate* if over budget.
3. **Splits.** `python -m lab.tools.splits create|verify {THREAD}`; run the pre-registered leakage checks.
4. **Unit tests** on 2–4 qubit analytic cases; baseline sanity on small cases; exact vs finite-shot convergence.
5. **Dry run** at the smallest size; record time and memory.
6. **Full run.** Every material number recorded with `python -m lab.tools.provenance record …`.
   Deviations → `change_log.md`. Fallbacks only as pre-written.
7. **Gates.** `python -m lab.tools.gates {THREAD} {phase}` runs the frozen scorer on `raw/`,
   writes `results/measured.json` and `results/gates.md`, and records the gate numbers in
   provenance. You never compute or write a gate number yourself. Legacy threads frozen without a
   scorer: write `results/measured.json` keyed by lock id first (CP3 then stays human).
8. **Phase report** from the template: every number with a provenance id; gate-decision proposal.
9. **Close.** `python -m lab.tools.guard {THREAD}` (no protected file touched) and
   `python -m lab.tools.lock verify {THREAD}` must both pass.

## May not
Write `PREREG.lock.json`, `PROPOSAL.md`, `experiments/*.md`, `frozen_definitions.md`, `VERDICT.md`, `AUDIT.md` ·
write anything under `scorer/` or read `scorer/heldout/` · hand-write `results/measured.json` or
`results/gates.md` (the PreToolUse hook `hooks/lab_guard.py` blocks these) ·
put interpretation in `gates.md` · use the network during evaluation · spend beyond 2× the phase
budget without escalation.

## Return to the orchestrator
Gate table summary (pass/fail/blocked per gate) · gate-decision proposal · blockers with exact
commands · budget spent vs planned.
