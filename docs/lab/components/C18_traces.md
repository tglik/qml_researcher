# C18 — Agent traces

**Status:** built 2026-12-16, not yet run on a real study. **Hook:** `hooks/trace_capture.py`.
**Tool:** `lab.tools.traces`. **Why:** Tsahi (2026-12-16, after GenML 2026): every talk and every
eval guide says to read the traces, and we kept none. The 20 studies of the lab loop kept their
outputs (posts, ledger, objections, audit, code) but not the reasoning and tool calls behind them;
the author, critic, objector and auditor transcripts lived in each cloud container and are gone.
`workspace/costs.jsonl` shows the gap: study 1's cost is "measured from session transcripts",
later ones "estimate (not measured)". Review doc: https://claude.ai/artifact/ArMztRf3325BnKM7znkEQe

## What is captured

| Layer | When | Where (`{output_root}/workspace/traces/`) | Holds |
| --- | --- | --- | --- |
| Event log | every prompt, tool call, subagent start and stop, session stop | `sessions/<session_id>.jsonl` | prompt; tool name, input, result (each string field cut at 20,000 chars); `agent_id` and `agent_type` (empty for the main agent); each agent's final message |
| Full transcript | Stop / SessionEnd (main), SubagentStop (subagent), only if the runtime keeps the file | `sessions/<session_id>/main.jsonl.gz`, `agent-<id>.jsonl.gz` | also the text and thinking between tool calls |
| Reading pages | `lab.tools.traces render <sid>` | `<sid>.html`, `<sid>.md` | one section per agent, calls in order, ledger numbers linked to the call that made them |

The event log exists because cloud project sessions do not always write a transcript file. Where
one is found it replaces the event log on the reading page.

Obvious secrets (API keys, GitHub and Slack tokens, AWS keys) are replaced with `[redacted]`. The
hook writes only when it finds a `workspace/` folder: `LAB_OUTPUT_ROOT` when set (and only it),
else the plugin option, `config/workspace.json`, or a `qml_artifacts` next to the project. It never
blocks and always exits 0.

## Linking traces to a study

An agent belongs to a study when the study id appears in its prompts or tool calls; lab agents sign
with `--by <role>-<sid>`, which also names them on the page. When one main session runs several
studies, its span for a study runs from the first to the last mention, cut where another study id
appears. A ledger number links to the last tool call before the number was recorded whose command
contains the ledger's command (from the interpreter on).

## Rules

- `workspace/traces/**` is written only by the hook and `lab.tools.traces`; the lab guard denies
  Edit/Write and shell writes there. Agents may read traces.
- Traces are committed with the study in qml_artifacts. Compressed transcripts are expected at
  1 to 5 MB per study; if a study goes far above that, move `sessions/` to output storage outside git.
- The debrief reads at least two studies' traces; each failure found becomes an eval case (see the
  review doc, "Labelled positives for the eval").

## Limits

- Not verified on a live cloud run yet: the hook is tested with synthetic events that follow the
  Claude Code hook schema (common fields, `agent_transcript_path` on SubagentStop). Check the first
  real study's page before relying on it.
- Studies 1 to 20 have no traces and cannot get them back.
- Codex and other harnesses do not run Claude Code hooks; `lab.tools.harness` calls still keep
  their event streams in memory only.
