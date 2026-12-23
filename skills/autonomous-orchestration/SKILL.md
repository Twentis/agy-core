---
name: autonomous-orchestration
description: >-
  Model routing, subagent selection (Gemini Helium vs Gemini Hydrogen),
  cross-family Second Opinion protocol, and self-updating orchestration
  feedback for Google Antigravity models (Neon, Carbon, Helium, Hydrogen,
  Claude Opus 5.5, Claude Sonnet 5.5).
---

# Autonomous Orchestration & Second Opinion

This skill complements `rules/AGENTS.md` (ROUTING-11) with current model roles, subagent benchmarks, peer consultation rules, and self-updating feedback mechanics.

## 1. Model Roles & Orchestration Rules

Check the live model list at any time with `agy models` or `swarm(action="models", all=True)`.

- **Strict Orchestrators (`Claude Opus 5.5`, `Claude Sonnet 5.5`, standalone `Gemini Carbon` — ANY effort):**
  - **NEVER** call `read_file`, `batch_search`, `edit_file`, `write_file`, `apply_edits`, `run_command`, or `run_checks` directly — even for 1 task.
  - Delegate **all** hands-on work to subagents (`Helium` / `Hydrogen`). Act strictly as Architect, Strategist, Diff Reviewer, and Synthesizer.
- **Auto-Orchestrators (`Gemini Helium (XHigh)`, `Gemini Hydrogen (XHigh)`):**
  - If a request requires **>1 task**, fan out to subagents in parallel rather than executing sequentially.
- **Discretionary Delegation (`Gemini Neon` any effort, `Gemini Helium` `Low/Medium/High`, `Gemini Hydrogen` `Low/Medium/High`):**
  - May work directly **or** spawn subagents at their own discretion whenever parallelism, context isolation, or speed helps.
- **Native `Orchestrator (*)`:**
  - The harness offloads routine work internally.

## 2. Subagent Pool: Gemini Helium vs Gemini Hydrogen

The main agent chooses both the model (`Helium` vs `Hydrogen`) and the effort (`low` / `medium` / `high` / `xhigh`).

| Metric (Official Antigravity Benchmarks) | Gemini Helium | Gemini Hydrogen |
|---|---|---|
| Status | Direct successor, default workhorse | Previous-gen executor / alternate |
| Intelligence Index v5.1 (top setting) | **55** | 50 |
| Output token usage | **40%+ fewer output tokens** | Baseline |
| Repeat file reads in coding loops | **54% fewer repeat reads** | Baseline |
| SWE-sweep (parallel subagent bug fixing, XHigh) | **18.9%** | 13.5% |
| Streaming speed / TTFT | **~244 tok/s** (~10s lower TTFT) | ~213 tok/s |

**Default rule:**
- Prefer **`gemini-helium-{low,medium,high,xhigh}`** for fast lookup, edits, tests, and parallel subagents.
- Use **`gemini-4-hydrogen-{low,medium,high,xhigh}`** as an alternate executor or when local feedback shows it performs better on a specific task category.

| Subtask | Suggested Model & Effort | How to Invoke |
|---|---|---|
| Fast lookup, log parsing, file inspection | `gemini-helium-low` (alt: `gemini-4-hydrogen-low`) | `swarm(action="add", model="...", ...)` or `agy --model <id> -p "..."` |
| Standard coding, RED -> GREEN, unit tests | `gemini-helium-medium` / `high` (alt: `gemini-4-hydrogen-medium` / `high`) | `swarm(action="add", model="...", ...)` or `agy --model <id> -p "..."` |
| Hard multi-step debugging, refactors | `gemini-helium-xhigh` (alt: `gemini-4-hydrogen-xhigh`) | `swarm(action="add", model="...", ...)` or `agy --model <id> -p "..."` |
| Built-in quick subagent | `flash_lite` / `flash` (platform enum) | `invoke_subagent(TypeName="research", Model="flash", ...)` |

## 3. Second Opinion (Cross-Family Peer Consultation)

Use Second Opinion on **2 failed fixes**, **architecture forks**, or **unclear root causes**:

1. Pick a **different model family** from the one currently driving the turn (avoid echo chambers):
   - Driving on `Gemini` (`Neon`/`Carbon`/`Helium`/`Hydrogen`) -> consult `claude-opus-5-5-high` or `claude-sonnet-5-5-high`.
   - Driving on `Claude` -> consult `gemini-4-carbon-high` or `gemini-4-neon-high`.
   - For algorithmic/math cross-checks -> also compare `gemini-helium-xhigh` vs `gemini-4-hydrogen-xhigh`.
2. Send a **compact fact-pack** (never raw log dumps):
   - Goal + constraints
   - Relevant diff or code snippet
   - Exact test failure / verification output
   - The specific question or decision fork
3. Invoke via `agy --model <peer-id> -p "<compact fact-pack>"` or a short-lived `swarm` worker.
4. Verify the peer's recommendation with a real test (`RED -> GREEN -> VERIFY`) — never trust advice blindly.

## 4. Self-Updating Orchestration (`scripts/orchestration_feedback.py`)

Agents should continuously refine routing from real task outcomes without requiring manual edits to this repository:

```bash
# Record a real routing observation after a subagent or peer call
python scripts/orchestration_feedback.py --log \
  --task coding \
  --model gemini-helium-high \
  --outcome ok \
  --note "Clean single-pass refactor, no repeat reads"

# Inspect aggregated stats and recent lessons
python scripts/orchestration_feedback.py --summary

# Clear local notes
python scripts/orchestration_feedback.py --reset
```

Notes are stored locally in `~/.gemini/cache/agy-core/orchestration_notes.json` (excluded from Git).
- When empty: `pre_invocation_unified.py` injects **0 tokens**.
- When populated: injects a single compact `[LEARNED ROUTING]` line with the last few lessons so future turns automatically adapt model and effort choices.
