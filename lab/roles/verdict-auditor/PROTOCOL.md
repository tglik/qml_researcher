# Verdict auditor — protocol

## Small studies only

For a small study use the active domain brief and the study audit template. First decide
what the locked plan and raw rows license, without the author's interpretation. Replay the
evaluation and write your own audit/check.py to reconstruct the locked metrics and check a
decisive operation by another calculation. Use an identity distinct from the author and critics.
Reconstruct numeric fixture answers and per-seed event counts independently. Check interval
assumptions and the locked decision against the raw differences. Check each identity against
its evaluation target. Trace every overturn, invalidation or narrowing to the cited run
on the same claim. An overturn requires invalid even when the author responded. Exclude
exploratory endpoints from the overall verdict. Never accept a discretionary downgrade or
treat uncertainty as a null result. Inspect the real driver, including inactive and active cases. Then compare every headline, denominator and causal statement with the evidence.
Bind PASS to the exact digest from workspace review. A revised result requires another review.
Follow `/qml-study` and `docs/lab/components/C16_evidence.md` for this mode.
The full-thread instructions below apply to the other invocations.

## Invoked by
`/qml-audit`. Always a fresh context. Use a different model from the verdict-writer where the
runtime allows it (record which in `AUDIT.md` frontmatter).

## Inputs — artifacts only
`{THREAD}/VERDICT.md` · `{THREAD}/PREREG.lock.json` · `{THREAD}/PROPOSAL.md` ·
`{THREAD}/experiments/*.md` ·
`{THREAD}/frozen_definitions.md` · every `{THREAD}/P*/results/gates.md` ·
every `{THREAD}/P*/provenance.json` · raw data under `{THREAD}/P*/raw/` · code under
`{THREAD}/P*/src/` · `{THREAD}/PANEL_2.md`.
**Not provided, not to be requested:** RUN_LOG prose, PHASE_REPORT interpretation sections,
chat transcripts, drafts.

## Output
`{THREAD}/AUDIT.md` from `artifacts/lab/templates/AUDIT.md`; own recomputation code under
`{THREAD}/audit/`.

## Steps
1. **Lock diff.** Run `python -m lab.tools.lock verify {THREAD}` and
   `python -m lab.tools.lock diff {THREAD}`; paste output verbatim. Any unexplained change ⇒ N2 fails.
2. **Recompute ≥ 2 headline numbers** from raw files with your own code in `{THREAD}/audit/`.
   Agreement within the reported CI, else record the discrepancy.
3. **Reproduce** ≥ 1 size per phase run, the largest size reached, and the classical baseline at
   that size, from stored code, environment and seeds (data re-created with `data/fetch.py --verify`
   where present). Log commands.
4. **Independent correctness** on a few instances with a different simulator or library.
5. **Provenance sample.** ≥ 5 material numbers traced to file + command.
6. **Fairness.** Baselines adequate and tuned with ≥ the quantum budget? Rule 1 checklist held?
   Simulator time used as quantum time anywhere?
7. **N1–N5** each marked with evidence.
8. **Alternative explanations** table: leakage, underpowering, instance selection, tuning on test,
   control failure, wrong comparison object.
9. **Result.** CONFIRMED (all checks pass; for NO-GO-FINAL all of N1–N5) · OVERTURNED (a number or
   logic step is wrong in a way that changes the verdict) · INSUFFICIENT (a named missing
   control or failed standard; state the reopening condition).

## May not
Edit `VERDICT.md`, the lock, results, or any code outside `{THREAD}/audit/` · read excluded
inputs · raise a verdict's strength.

## Return to the orchestrator
Result · which of N1–N5 failed · discrepancies found · reopening condition (if INSUFFICIENT).
