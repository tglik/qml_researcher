# Domain packs

The lab's engine (backlog, ingest gate, study lifecycle, workspace, traces, panel, judge evals) is
meant to serve more than one research field. Everything specific to a field lives in a **domain
pack**: a directory with a `pack.json` (schema `lab-pack@1`) and the files it names.

This is stage 1 of the engine/domain split (proposal: https://claude.ai/artifact/1Jd2Uv9fjX3LMDpitkQYUi).
The engine still lives in this repo; stage 3 moves it to its own repo once a second domain has run.

| Pack | Where | Use |
|---|---|---|
| `qml` | `domains/qml/` | The QML lab. Reproduces the pre-split behaviour exactly (`tests/lab/test_pack.py`). |
| `example` | `domains/example/` | Engine tests and the template for a new domain. No real research content. |

A real non-QML domain keeps its pack in its own artifacts repo, at `<output_root>/pack/`, so its
backlog, studies and pack travel together and never touch `qml_artifacts`.

## Which pack is active

First match wins:

1. `$LAB_PACK`: a `pack.json` or a directory holding one (plugin option `pack` sets it).
2. `<output_root>/pack/pack.json`: the domain's artifacts repo carries its own pack.
3. `domains/qml/pack.json`: the default, so existing QML setups need no change.

```
python -m lab.tools.pack show              # active pack, rungs, bets, files
python -m lab.tools.pack brief [ROLE]      # what a role or skill must read and use for this pack
python -m lab.tools.pack check [PATH]      # validate a pack.json
```

## Guard against writing into the wrong lab

A project that runs one domain sets `LAB_EXPECT_PACK=<pack id>` (e.g. `ml-algos`). Every lab tool
then refuses to run, before writing anything, if output_root or `$LAB_PACK` resolve to another
pack. Without it, an unset `LAB_OUTPUT_ROOT` falls back to `config/workspace.json`, which points at
the QML artifacts repo on Tsahi's Mac.

## What a pack defines

| Key | Used by | QML value |
|---|---|---|
| `lab_context`, `attacker_angles` | panel judge prompts | three-person QML startup; dequantization, simulability, … |
| `regions` | `backlog add --region` | classical-data, quantum-native, other |
| `rungs`, `bets`, `bet_rungs` | value gate, lanes, explainer bet kind | 1 sharp negative / dequantization … 6 advantage on real hardware |
| `potential` | `backlog score --gate potential` | the seven advantage-potential questions |
| `case` | explainer front matter and lint caps | `quantum_case`, "Why quantum, honestly" |
| `explainer_headings` | explainer lint | the eight / nine headings |
| `files.criteria` | every judge, critic and screen | `criteria/qml_domain.md` |
| `files.potential`, `files.method`, `files.hardware` | screen, explainer | `criteria/*.md` |
| `files.rubrics` | `lab.tools.panel` | `domains/qml/rubrics/` |
| `files.roles` | `pack brief <role>` overlays | none for QML |
| `render` | `qml_artifacts/scripts/render_backlog.py` (reads `<repo>/pack/pack.json`) | site name, case labels, bet labels |
| `people` | (stage 3: autonomy config and escalation) | meir, adi, tsahi |

## How roles and skills use it

Role and skill files were written for QML. The ones on the study / ingest path (`qml-study`,
`qml-ingest`, `qml-build-on`, `qml-open-problems`; roles screen-analyst, lab-archivist, explainer,
explanation-checker, variant-generator) start with `python -m lab.tools.pack brief`. For the QML
pack the brief says the file applies as written. For another pack it lists the substitutions and
prints the pack's overlay `roles/<role>.md`, which replaces the QML-specific parts of that role.
A new domain writes overlays for the roles whose QML steps do not transfer (the screen analyst's
G1 readout / loading gate is the obvious one).

## Not generalized (on purpose)

- The formal lab pipeline (`/qml-lab`, intake → screen → prereg → run → verdict → audit → promote),
  `criteria/lab_method.md` and its gates G0–G3: unused since small studies replaced it. A new domain
  writes its own `method` file instead.
- Paper review, deep research, primitive transfer, daily scout, hypothesis synthesis.
- The planted-flaw and verdict evals (`flaweval.py`, `eval_verdict.py`) and their items: QML content.
- Skill names keep the `qml-` prefix until stage 3.

## Starting a new domain

1. Create the domain's artifacts repo and copy `domains/example/` to `<repo>/pack/`.
2. Edit `pack.json`, write `criteria.md`, `potential.md` and role overlays; run `pack check`.
3. Copy `qml_artifacts/scripts/render_backlog.py` (and `backlog_assets/`) if the domain wants the site.
4. Point `output_root` (plugin option or `LAB_OUTPUT_ROOT`) at the repo; `pack show` should name it.
