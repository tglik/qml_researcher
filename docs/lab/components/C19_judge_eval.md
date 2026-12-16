# C19 Judge eval: measured miss rate and false-alarm rate for the critic and the auditor

## Why

Every judge in the lab was trusted without a measurement. The auditor passed 20 of 20 studies, and
all 20 critique responses say "changed: yes". A set of flaws alone cannot tell a sharp judge from one
that rejects everything. That was the planted-flaw eval's problem (C10): discrimination 0.06. So
every item here is a **pair**: a flawed excerpt and its sound twin, which differs only in the fix.
With labelled positives (sound) and negatives (flawed) we get both error rates:

- **catch rate** (TPR): flawed items called FLAWED. A miss is a false negative.
- **pass rate on sound items** (TNR): sound items called SOUND. A false alarm is a false positive.
- **discrimination** = TPR - (1 - TNR). A kill-everything judge scores 0.
- **names the mechanism**: the flawed-item answer contains one of the item's mechanism words.
  Catching a flaw for another reason does not count as naming it.

"Positive" here means *sound work*, not *real quantum advantage*. We cannot supply true advantage
claims, but we can supply correct studies. Soundness judges (critic, auditor, objector) are scored
on this set. Idea-selection judges (screen, panel, tournament) need a different set: a backtest on
field-confirmed versus dequantized claims (not built yet).

## Items

`tests/fixtures/lab/judges/items.jsonl` holds 14 pairs (28 items) built from real failures of lab
studies 1 to 20: author corrections, objections that flipped a result, and audit findings. Each is
written as the excerpt the judge would have seen. The source is `scripts/lab/build_judge_items.py`.
Edit the excerpts there, rebuild, and run `check`. Rewriting an item supersedes earlier answers to it.

Stage decides the role. A `design` item goes to the critic (before the run). A `results` item goes
to the auditor (before release).

Labels are `proposed` by the agent that wrote the item and confirmed once by a person
(`judge_labelling_sheet.md`). All 28 were confirmed by Tsahi on Dec 16 2026. Rejected items are left
out of every score. New items start as `proposed` and stay provisional until confirmed.

## Commands

    python -m lab.tools.judgeeval check
    python -m lab.tools.judgeeval prompt r07-f
    python -m lab.tools.judgeeval run --seat <seat> --runs 3          # where a harness CLI is signed in
    python -m lab.tools.judgeeval record --judge opus-subagent --answers answers.jsonl
    python -m lab.tools.judgeeval report
    python -m lab.tools.judgeeval sheet --md judge_labelling_sheet.md

In the cloud no harness CLI is signed in. Run each prompt in a fresh subagent with no tools and
`record` the answers.

## Results (Dec 16 2026, labels confirmed by Tsahi; one fresh tool-free subagent per answer)

| judge | runs | catch rate | pass rate on sound | discrimination |
|---|---|---|---|---|
| Opus, all | 3 | 0.81 (0.67-0.90) | 0.83 (0.69-0.92) | 0.64 |
| Opus, design (critic) | 3 | 0.86 | 0.76 | 0.62 |
| Opus, results (auditor) | 3 | 0.76 | 0.90 | 0.67 |
| Sonnet, all | 1 | 0.93 | 0.50 | 0.43 |
| Sonnet, design (critic) | 1 | 1.00 | 0.29 | 0.29 |

- Opus gives the same verdict in all 3 runs on 24 of 28 items. Its errors are systematic, not noise,
  so majority-of-3 does not help (11/14 caught, 12/14 passed).
- Missed by Opus every time: r03-f (non-adaptive arm cannot work by construction) and r06-f
  (interval from a single data split). r12-f (code uses a Bonferroni k that differs from the lock)
  is caught 1 time in 3. Sonnet misses r06-f too.
- Flagged sound items: r10-s by Opus every time, r13-s 2 of 3, r03-s and r09-s once.
- Sonnet flags half the sound items and 5 of 7 sound designs. As a critic it is close to
  kill-everything, so it is not a cheap stand-in for Opus.
- When a flaw is caught, the mechanism is named every time.
- On the first draft the judges found real second flaws in 3 sound twins (r01, r03, r11), which were
  fixed before labelling. Twin contamination is the main way this eval goes wrong, as in C10.

## Limits

- 14 pairs give wide intervals (about +-0.15 with 3 runs).
- All items and all judges are Claude. The items were written by the same model family that judges them.
- The excerpts are short. A judge that reads a whole study has more to go on and more to get lost in.

## Next

1. GPT via Codex on the Mac, 3 runs: does a second family catch r03-f, r06-f and r12-f?
2. Do not tune the critic or auditor prompt on these 28 items; any prompt change is scored on new,
   held-out pairs.
3. Add pairs from every new correction or flipped objection. Build some sound items true-first
   (a correct study, then inject a flaw) so the positives do not all come from our failures.
