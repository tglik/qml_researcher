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

Labels are `proposed` by the agent that wrote the item and confirmed once by a person (about 2
hours, `judge_labelling_sheet.md`). Rejected items are left out of every score. The report prints
how many labels are confirmed. Until a person confirms them, the numbers are provisional.

## Commands

    python -m lab.tools.judgeeval check
    python -m lab.tools.judgeeval prompt r07-f
    python -m lab.tools.judgeeval run --seat <seat> --runs 3          # where a harness CLI is signed in
    python -m lab.tools.judgeeval record --judge opus-subagent --answers answers.jsonl
    python -m lab.tools.judgeeval report
    python -m lab.tools.judgeeval sheet --md judge_labelling_sheet.md

In the cloud no harness CLI is signed in. Run each prompt in a fresh subagent with no tools and
`record` the answers.

## Pilot (Dec 16 2026, Opus, one fresh subagent per item, labels unconfirmed)

| | catch rate | pass rate on sound | discrimination |
|---|---|---|---|
| all (14 + 14) | 0.79 (0.52-0.92) | 0.79 (0.52-0.92) | 0.57 |
| design (critic) | 0.86 | 0.71 | 0.57 |
| results (auditor) | 0.71 | 0.86 | 0.57 |

- Missed: r03-f (non-adaptive arm constant by construction; caught in an earlier run, so verdicts
  vary from run to run), r06-f (interval from one split), r12-f (code uses the wrong Bonferroni k).
- False alarms: r03-s, r10-s, r13-s. Each names a plausible second problem (learner absorbs the
  frame correction; 0.25 grid too coarse; control interval reaches below the +5 gate). A person must
  decide whether these are second flaws in the twin (fix the twin) or judge errors.
- On the first draft the judges found second flaws in 3 of my sound twins (r01, r03, r11), which
  were then fixed. Twin contamination is the main way this eval goes wrong, as in C10.
- When a flaw is caught, the mechanism is named every time.

## Limits

- 14 pairs give wide intervals (about +-0.2). One run per item hides run-to-run variance. Use
  `--runs 3` for a real measurement.
- All items and the pilot judge are Claude. The labels are an agent's until a person confirms them.
- The excerpts are short. A judge that reads a whole study has more to go on and more to get lost in.

## Next

1. A person confirms or rejects the 28 labels.
2. Three runs per item for each judge seat: Opus, Sonnet, and GPT via Codex on the Mac.
3. Add pairs from every new correction or flipped objection. Build some sound items true-first
   (a correct study, then inject a flaw) so the positives do not all come from our failures.
