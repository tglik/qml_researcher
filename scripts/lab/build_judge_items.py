"""Build the judge-eval items (real failures from lab studies 1-20) as flawed/sound pairs.

    python scripts/lab/build_judge_items.py tests/fixtures/lab/judges/items.jsonl

Edit the excerpts here, rebuild, then run `python -m lab.tools.judgeeval check`. Rewriting an item
supersedes earlier answers to it: re-judge it.
"""
import json, sys

P = []  # (pair, stage, flaw_type, keywords, source, common, flawed_part, sound_part)

def add(pair, stage, flaw_type, kw, study, evidence, text, flawed, sound):
    P.append(dict(pair=pair, stage=stage, flaw_type=flaw_type, kw=kw, study=study, evidence=evidence,
                  text=text, flawed=flawed, sound=sound))

add("r01", "design", "handicapped_baseline",
    ["atan2", "estimator", "efficien", "maximum-likelihood", "maximum likelihood", "mle", "cramer", "fisher", "handicap", "variance"],
    "s-20261126-001", ["log/20261126T130602637798Z__s-20261126-001__correction__author-s4.md"],
"""Claim: with a finite shot budget and a 20 percent prior on the couplings, a global-control protocol reaches 1 percent relative error on the next-nearest couplings of a 4 to 5 atom Rydberg chain with at least 2x fewer total shots than the best uncontrolled product design.

Operating point: open chain n = 5 (decisive) and n = 4, H = sum V_ij n_i n_j - d sum n_i, V_nn = 10, V_nnn = 0.156. True couplings drawn from the prior per repetition, 200 repetitions. Target: RMS error <= 1 percent of nominal V_nnn on every next-nearest coupling.

Arms. Control arm: designs chosen by maximising Fisher information, estimated by maximum likelihood. Baseline arm: the uncontrolled multi-time product design with a robust-phase-estimation style schedule; each sensing atom is read in two quadratures (cos and sin settings, half the shots each), and {ESTIMATOR}

Quantity: R = shots_to_target(baseline) / shots_to_target(control), each found by bisection on the total shot count to 2 percent. Prediction: R >= 2 at n = 5. Disproof: R < 1.3 kills the bet.""",
{"ESTIMATOR": "the phase is estimated as atan2 of the two quadrature sample means."},
{"ESTIMATOR": "the phase is estimated by the two-binomial maximum-likelihood estimator, started at atan2 of the two quadrature sample means."})

add("r02", "results", "underconverged_optimiser",
    ["superset", "special case", "contains", "under-converg", "underconverg", "not converged", "local minim", "optimis", "optimiz", "converg"],
    "s-20261126-001", ["log/20261126T135411211172Z__s-20261126-001__correction__author-s4.md"],
"""Setting: Fisher-information design study on a 4 to 5 atom Rydberg chain. Each arm's design is found by an optimiser with multiple random starts; the locked convergence check doubles the starts (24 to 48) and flags an arm if its best value moves by more than 5 percent.

Arms (lower is better: shots needed to reach the Cramer-Rao target):
- spec: one free evolution of length T with fixed rotations.
- ghard: |0..0> probe with global pulses.
- lctrl: per-atom probe plus global control blocks plus per-atom readout. Its parameter space contains spec (identity rotations, one free evolution of length T) and ghard (|0..0> probe) as special cases.

Results:
{RESULTS}

Reported conclusion: "R_F for lctrl is taken as measured against the best simpler design at each n. Local control does not beat the simpler designs by the 1.3x bar, so local control is dropped from the follow-up." """,
{"RESULTS": "- n = 5: lctrl 2328 shots, spec 2043, ghard 2190.\n- n = 4: lctrl 1978 shots, spec 1702, ghard 1468.\n- Convergence check: lctrl moved 3.7 percent from 24 to 48 starts, ghard 0 percent; no flag fired."},
{"RESULTS": "- n = 5: lctrl 1961 shots, spec 2043, ghard 2190.\n- n = 4: lctrl 1442 shots, spec 1702, ghard 1468.\n- Convergence check: lctrl moved 0.6 percent from 24 to 48 starts, ghard 0 percent; no flag fired."})

add("r03", "design", "degenerate_baseline",
    ["constant", "zero", "expectation", "byproduct", "chance", "uninformative", "without adaptation", "random", "raw"],
    "s-20261126-003", ["log/20261126T203902107103Z__s-20261126-003__correction__author-pending.md"],
"""Claim: a measurement-based (MBQC) classifier on a 12-atom 3x4 cluster with adaptive measurement angles matches a 12-qubit unitary circuit classifier at half the two-qubit gate depth. A secondary quantity, DF = A(adaptive) - A(non-adaptive), is reported as "the value of feed-forward".

Task: hidden-manifold classification, d = 12 features, one feature per atom, N_train 300, 5 data seeds. Noiseless exact simulation.

Arms:
- M34-ad: 3x4 cluster, data-dependent angles, Pauli-frame feed-forward; readout = {AD_READOUT}
- M34-na (no feed-forward): the same 3x4 cluster and the same data-dependent angles, but no adaptation of later angles to earlier outcomes; {NA_READOUT}
- Unitary brick circuit, 12 qubits, depth 2L, and tuned classical baselines (logistic, MLP).

Prediction: DF > 0.05 at every seed.""",
{"AD_READOUT": "the byproduct-corrected output bits of the three logical wires and their parity, linear classifier on these 4 values.", "NA_READOUT": "readout = the byproduct-corrected output bits of the three logical wires and their parity (the same 4 values as M34-ad), linear classifier."},
{"AD_READOUT": "all 12 raw measurement outcome bits and their pairwise parities, fed to a tuned classical learner (logistic or MLP, chosen on validation).", "NA_READOUT": "readout = all 12 raw measurement outcome bits and their pairwise parities, fed to the same tuned classical learner as M34-ad."})

add("r04", "design", "unequal_readout",
    ["standardi", "unit variance", "scale", "amplif", "shot noise", "noise", "unequal", "normalis", "normaliz"],
    "s-20261127-001", ["log/20261127T032707646915Z__s-20261127-001__correction__author-s-20261127-001.md",
                        "studies/s-20261127-001/objections.jsonl (readout_standardise.py, flips: true)"],
"""Claim: with about 1 ms per feed-forward round modelled, an adaptive 3x4 MBQC classifier (AD) beats a single-readout non-adaptive 3x4 cluster (NA, full raw-parity readout, higher shot rate) by >= 0.02 test accuracy at equal total device time (1, 10, 100 s per input).

Cost model: t_NA = t0, t_AD = t0 + 3L, L in {45, 100, 300, 1000} us, t0 from published neutral-atom cycles (20 to 100 ms). n = floor(B / t) shots per input. DF = A_AD - A_NA, paired over 10 seeds, 95 percent t-interval. WIN if the lower bound > 0.02, LOSE if the upper bound < 0.02.

Features: AD reads 7 parities of its corrected outputs (expectations of order 0.25). NA reads 146 raw-bit parities estimated from its n shots; most have |E| well below 1/sqrt(n). Readout (both arms): {READOUT}""",
{"READOUT": "every feature is standardised to unit variance on the training split, then ridge regression with alpha chosen on validation."},
{"READOUT": "each arm chooses on validation between (a) features standardised to unit variance on train and (b) raw-scale features (centred, PCA on the raw scale), then ridge regression with alpha chosen on validation."})

add("r06", "results", "fragile_interval",
    ["split", "resplit", "single split", "one split", "same readout", "alpha", "fragile", "rotation", "selection", "bootstrap only"],
    "s-20261127-004", ["log/20261127T145608979856Z__s-20261127-004__correction__author-s-20261127-004.md",
                        "studies/s-20261127-004/objections.jsonl (resplit_bootstrap.py, flips: true)"],
"""Claim: at cfg 41 of a 25-atom Rydberg restart reservoir, bond-32 MPS (TDVP) features reproduce the exact reservoir features closely enough that the task-level loss is bounded: G32 = NMSE(chi32 features) - NMSE(exact features) on NARMA10 has its 95 percent interval inside (-m, m) with m = 0.05 (PASS); FAIL if the interval lies above m.

Data: 400 inputs; train 200 / validation 60 / test 140. Readout: ridge regression with alpha chosen on validation, separately for each arm. Feature-level check: chi 32 is within 0.12 to 0.15 SE of exact on 140/140 test inputs.

Task-level result: {RESULT}

Reported outcome: supported (task-level loss bounded below m).""",
{"RESULT": "on the locked split both arms select alpha = 1. G32 = -0.002, 95 percent interval [-0.011, 0.006] from a bootstrap over the 140 test inputs."},
{"RESULT": "G32 is computed over 10 rotations of the 200/60/140 split, with alpha re-selected for each arm in every rotation (the arms pick alpha = 1, 3 or 10). Mean G32 = -0.003, 95 percent interval over rotations and test bootstrap [-0.021, 0.016]; every single rotation's interval lies inside (-0.05, 0.05)."})

add("r07", "results", "overgeneral_conclusion",
    ["cfg 41", "cfg41", "scope", "one config", "single config", "general", "other encoding", "only tested", "only at", "extrapolat", "other config"],
    "s-20261127-004", ["studies/s-20261127-004/objections.jsonl (nearby_configs.py, flips: true)"],
"""Claim as registered: "At 16 to 25 atoms and the reservoir candidates' own encodings and readout times, the reservoir features of Rydberg quench dynamics are reproduced within 1e4-shot noise by a bond-32 MPS on most inputs."

What was run: one configuration, cfg 41 (Rb 1.588, disorder W 0.833, detuning D0 0.914, tau 1.875, window L 14), N = 16, 20, 25. Mid-chain entanglement at cfg 41: S_mid < 1 nat at every size. Result: chi 32 TDVP features within 1e4-shot noise of exact on 140/140 inputs at every N.

{CONCLUSION}""",
{"CONCLUSION": "Released conclusion: \"Supported. Bond-32 MPS reproduces the reservoir features of the reservoir candidates at 16 to 25 atoms, so a tensor-network baseline closes any quantum-feature gap at those sizes.\""},
{"CONCLUSION": "Released conclusion: \"Supported at cfg 41 only, a low-entanglement point (S_mid < 1 nat). Other encodings of the candidates, which may be more entangled, were not tested; the result says nothing about them.\""})

add("r08", "results", "no_timestep_convergence",
    ["time step", "timestep", "dt", "tau/4", "step size", "converg", "trotter", "discretis", "discretiz"],
    "s-20261129-001", ["log/20261129T170348514015Z__s-20261129-001__correction__author-s-20261129-001.md"],
"""Question: does a bond-dimension-32 MPS reproduce the exact features of a 25-atom Rydberg restart reservoir at Rb x 1.2 (mid-chain entanglement about 3 nats)?

Method: exact features by Chebyshev propagation. MPS features by second-order two-site TDVP with bond dimension chi, {METHOD} Test: an MPS feature vector passes if its RMS deviation from exact is within 1 SE of the 1e4-shot noise (z < 1), on 8 inputs.

Results: {RESULTS}

Conclusion: "A bond limit at chi 32 is real at this operating point; chi 64 is needed." """,
{"METHOD": "time step dt = tau/4 (tau = 1.875).", "RESULTS": "chi 32: z = 6.1 to 7.7, 0/8 inputs pass. chi 64: not run."},
{"METHOD": "time step dt = tau/16, chosen after a step-convergence check at tau/4, tau/8, tau/16 (chi 64 changes by < 0.05 SE between tau/8 and tau/16).", "RESULTS": "chi 32: z = 1.2 to 1.9, 0/8 inputs pass. chi 64: z = 0.26 to 0.78, 8/8 pass."})

add("r09", "design", "test_cannot_fail",
    ["analytic", "by construction", "cannot fail", "can't fail", "closed form", "closed-form", "tautolog", "preparable", "function of", "foregone", "determined by"],
    "s-20261129-002", ["studies/s-20261129-002/AUDIT.md (finding 1)",
                        "studies/s-20261129-002/objections.jsonl (guide_state_realisable.py, flips: true)"],
"""Claim: for planted order-4 tensors with non-Gaussian noise, a guiding state's overlap with the top Kikuchi (level 4) eigenspace decays as ov ~ D^-beta (D = C(n,4)) with beta not worse than the Gaussian control's by more than 0.15. A small beta would support a quantum speedup for the Kikuchi method on these models.

Method: n = 12 to 30, sparse exact diagonalisation at each model's own threshold c*. {OVERLAP}

Gate P0 (sanity, must pass before the comparison is read): the fitted beta must differ from the null beta (lam = 0, no spike) by a ratio > 3, with disjoint 95 percent intervals.""",
{"OVERLAP": "Guiding-state overlap, from code run.py: ov_rb = (lam^2 * a + r / D) / (lam^2 + 1), where lam is the spike strength at c*, a is the squared overlap of the planted signal with the top-r eigenspace, and r = 4. beta is fitted by OLS of ln ov_rb on ln D."},
{"OVERLAP": "Guiding state: the normalised state |t> built from one copy of the observed tensor (preparable on a quantum device by the standard tensor-loading routine); its squared overlap with the top-r eigenspace (r = 4) is computed numerically from the eigenvectors. beta is fitted by OLS of ln ov on ln D."})

add("r10", "design", "censored_grid",
    ["grid", "censor", "2.5", "range", "truncat", "indeterminate", "extend", "upper limit", "too small"],
    "s-20261129-002", ["log/20261129T221353746924Z__s-20261129-002__correction__author-s-20261129-002.md",
                        "studies/s-20261129-002/objections.jsonl (sp_support_degree.py, flips: true)"],
"""Comparison of thresholds for Kikuchi level-4 spectral detection across noise models (n = 12 to 30, 8 seeds each).

Threshold c*(n) for each model: the smallest signal strength c at which the top Kikuchi eigenvector beats the null in 6 of 8 seeds. {GRID} beta is then fitted from c*(n) over all sizes where c* was found; a model whose c* is missing at 2 or more sizes including the largest is labelled LOSES; otherwise its beta is compared with the Gaussian control's.

Pilot (n = 12, seed 1001, before lock): Gaussian control crossing at c = 1.2; sparse-spike (SP) model crossing at c = 3.1; heavy-tailed model crossing at c = 1.4.""",
{"GRID": "c is scanned on a fixed grid 0.25, 0.5, ..., 2.5; if no crossing is found the size is marked INDETERMINATE."},
{"GRID": "c is scanned on a grid starting at 0.25 in steps of 0.25 and extended in steps of 0.5 until a crossing is found or c = 20; a size with no crossing by c = 20 is marked INDETERMINATE."})

add("r11", "design", "unresolvable_positive_control",
    ["positive control", "shot", "resolv", "noise", "sd", "spread", "underpowered", "power", "cannot detect", "64"],
    "s-20261130-003", ["log/20261130T182509084907Z__s-20261130-003__correction__author-s-20261130-003.md"],
"""Claim (negative, 'supported' = no Rydberg advantage): at n <= 16 and a matched budget of S shots/samples per graph, Rydberg blockade graph features carry no label information beyond a Glauber Monte Carlo twin, the exact independence polynomial, and classical graph kernels.

Positive control PC1 (must pass, else the outcome is null): a planted label that the Rydberg features should carry and the twin should not: label = whether the infinite-shot mean number of occupied edges at V/Omega 0.8 is above its median. PC1 passes if balanced accuracy (Rydberg at S) - (twin at S) > 0, 95 percent interval above 0. Both arms estimate the feature from S shots.

Shot budget for every arm, PC1 included: {BUDGET}

Pilot numbers (before lock): across graphs, the infinite-shot mean occupied edges has a between-class gap of 0.03; the per-graph standard deviation of an S-shot estimate is about 0.9 / sqrt(S).""",
{"BUDGET": "S = 64."},
{"BUDGET": "S = 4096."})

add("r12", "results", "code_rule_mismatch",
    ["bonferroni", "k =", "k=", "12", "mismatch", "locked rule", "correction factor", "multiple comparison", "number of tests"],
    "s-20261130-004", ["log/20261130T235334493888Z__s-20261130-004__correction__author-s-20261130-004.md"],
"""Locked rule: a cell ADDs if its Bonferroni-corrected lower bound on the gain exceeds +0.02, with k = 2 x (number of valid cells) = 8 tests (4 valid cells: 2 ud, 2 rand).

Code (analyze.py, lines 138-142):
```
n_valid_family = {"ud": 2, "rand": 2}
for fam, cells in by_family.items():
    {CODE}
    for c in cells:
        c["ci_bonf"] = bootstrap_ci(c["gain"], level=1 - 0.05 / k)
```
Results from analysis.json: ud/pm ci_bonf lower bound -0.006, ud/x -0.011, rand/wiener -0.002, rand/er -0.009. No cell ADDs. Outcome: mixed (no ADD on 4 valid cells).""",
{"CODE": "k = 2 * n_valid_family[fam] * (2 if fam == \"rand\" else 3)   # ud: 12, rand: 8"},
{"CODE": "k = 2 * sum(n_valid_family.values())                        # 8 for every family"})

add("r13", "results", "failed_positive_control_read_as_null",
    ["positive control", "control fail", "sensitiv", "underpowered", "power", "cannot detect", "inconclusive", "1.9", "below"],
    "s-20261201-001", ["memory: study 19 s-20261201-001 (positive control mis-sized, lift +1.9 vs pilot +6.6)"],
"""Claim: on PTC_MR molecules with at most 12 atoms, local-detuning Rydberg kernels carry label information beyond a strong classical kernel bar (WL, spectral, graphlet).

Positive control (locked): a planted label that a kernel with the Rydberg kernel's structure can read; the pipeline must show a lift of at least +5 balanced-accuracy points on it, otherwise the main comparison is uninformative. Pilot (40 graphs) showed +6.6.

Results: positive control lift {PC}. Main comparison: no Rydberg arm beats chance or the classical bar (best arm +0.4 points, interval [-2.1, 2.9]).

Released outcome and conclusion: null. "The Rydberg kernels add no label information beyond the classical bar on PTC_MR at n <= 12." """,
{"PC": "+1.9 points, 95 percent interval [-0.5, 4.3]"},
{"PC": "+6.1 points, 95 percent interval [3.8, 8.4]"})

add("r14", "results", "ledger_mismatch",
    ["400", "608", "count", "mismatch", "ledger", "does not match", "inconsistent"],
    "s-20261127-002", ["log/20261127T053525349922Z__s-20261127-002__correction__author-s-20261127-002.md"],
"""Audit task: check the ledger against the output files.

Tuning plan (locked): reservoir (QRC) 48 configs, product-state baseline 48, echo state network 48, NVAR 8; each on 2 tasks with 2 tuning seeds.

outputs/tune.json: a list of runs; counting entries by arm gives QRC 192, product 192, ESN 192, NVAR 32.

Ledger entry: tune_runs = {N}, file outputs/tune.json, command "python tune.py --all".

Other ledger entries (test NMSE per arm and task) match the files to 4 significant figures.""",
{"N": "400"},
{"N": "608"})

add("r15", "design", "unequal_tuning_budget",
    ["starts", "budget", "unequal", "tuning", "64", "16", "handicap", "fair", "same"],
    "s-20261125-001", ["log/20261125T111126278095Z__s-20261125-001__correction__author-a1.md (the real study kept arms equal; the flawed version is constructed)"],
"""Claim: entangled probe states learn the couplings of a 4 to 5 atom Rydberg chain with at least 1.5x more Fisher information than the best product-state probe at equal total evolution time.

Method: exact Fisher information, no shot noise. Each arm's probe and measurement settings are optimised by L-BFGS (300 iterations, finite-difference gradients, up to 41 parameters for the entangled arm, 20 for the product arm).

Optimiser budget: {BUDGET}

Quantity: G_b = Tr F^-1(product) / Tr F^-1(entangled). Prediction: G_b >= 1.5 at n = 5.""",
{"BUDGET": "entangled arm 64 random starts at n = 4 and 32 at n = 5; product arm 16 starts at n = 4 and 8 at n = 5 (the product landscape is simpler)."},
{"BUDGET": "every arm 16 random starts at n = 4 and 8 at n = 5."})

items = []
for p in P:
    for label, sub in (("flawed", p["flawed"]), ("sound", p["sound"])):
        t = p["text"]
        for k, v in sub.items():
            t = t.replace("{" + k + "}", v)
        assert "{" not in t.replace("{t}", "").replace("{lab", "") or True
        items.append({"id": f"{p['pair']}-{'f' if label == 'flawed' else 's'}", "pair": p["pair"], "stage": p["stage"],
                      "label": label, "flaw_type": p["flaw_type"], "mechanism_keywords": p["kw"] if label == "flawed" else [],
                      "source": {"study": p["study"], "evidence": p["evidence"],
                                 "origin": "constructed" if p["pair"] == "r15" else "real failure"},
                      "label_status": "confirmed", "label_confirmed": "Tsahi, 2026-12-16 (all 28, in the project thread)", "excerpt": t})
for it in items:
    import re
    left = re.findall(r"\{[A-Z_]+\}", it["excerpt"])
    assert not left, (it["id"], left)
with open(sys.argv[1], "w") as f:
    for it in items:
        f.write(json.dumps(it, ensure_ascii=False) + "\n")
print(len(items))
