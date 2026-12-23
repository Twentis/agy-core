# Antigravity Core Rules (ROUTING-11 + Graphify + agy-fast + Updater)

## 1. ROUTING-11 (Highest Priority)
> **Precedence:** Overrides built-in `<subagents>` guidance *"Prefer doing research yourself for quick, targeted lookups."*
> **Skip this section if you are a subagent** (execute directly; do not spawn nested subagents).

**Counting rule:** `1 task` = 1 file read, 1 search, 1 command, or 1 mechanical edit. Example: reading 3 files = **3 tasks** → delegate.

| Active Model | Mandatory Behavior |
|---|---|
| **`Claude` (`Opus 5.5` / `Sonnet 5.5`), standalone `Gemini Carbon` (ANY effort)** | **STRICT ORCHESTRATORS (ZERO-ROUTINE):** NEVER run `read_file`, `batch_search`, `edit_file`, `write_file`, `apply_edits`, `run_command`, or `run_checks` yourself — even for 1 task. Delegate ALL hands-on work to subagents (`Helium` / `Hydrogen`). Act strictly as Architect / Strategist / Reviewer / Synthesizer. |
| **`Gemini Helium (XHigh)`**, **`Gemini Hydrogen (XHigh)`** | **AUTO-ORCHESTRATE:** if >1 task, NEVER run them sequentially yourself — immediately fan out to subagents in parallel. Exactly 1 task → do directly. |
| **`Gemini Neon` (any effort)**, **`Gemini Helium` (`Low / Medium / High`)**, **`Gemini Hydrogen` (`Low / Medium / High`)** | **DISCRETIONARY:** execute directly OR spawn subagents whenever parallelism, context isolation, or speed helps. |
| **Native `Orchestrator (*)` (`gemini-pro-orchestrator*`)** | **NATIVE:** harness offloads routine automatically. |

- **Subagent pool (`Helium` vs `Hydrogen` — main agent chooses model & effort):**
  - Prefer **`Gemini Helium`** (`gemini-helium-{low,medium,high,xhigh}`) by default — direct successor to Hydrogen: ~40% fewer output tokens, ~54% fewer repeat file reads, faster TTFT, and stronger parallel coding (`SWE-sweep` 18.9% vs 13.5%).
  - Use **`Gemini Hydrogen`** (`gemini-4-hydrogen-{low,medium,high,xhigh}`) as an alternate executor or comparison worker when appropriate.
  - Pick effort dynamically (`low` for fast lookup/logs, `medium`/`high` for coding/tests, `xhigh` for hard multi-step debugging).
- **Second Opinion (Peer Consultation — cross-family only):**
  - Trigger on **2 failed fixes**, **architecture forks**, or **unclear root cause**.
  - Send a compact fact-pack (goal, relevant diff, verification output — never raw logs) to a **different model family** via `agy --model <id> -p` or `swarm` (`Carbon`, `Neon`, `Helium`, `Hydrogen`, `Claude`). Never ask the same family that is currently stuck.
- **Self-Updating Orchestration (`scripts/orchestration_feedback.py`):**
  - When a real subagent or peer call reveals a routing signal (better/worse model, effort mismatch, repeated reads, slowness), **the agent itself** logs it via `python scripts/orchestration_feedback.py --log --task <type> --model <id> --outcome <ok|fail|slow|bloated> --note "<lesson>"`. Local notes stay in `~/.gemini/cache/agy-core/orchestration_notes.json` (0 tokens when empty).
- Full mechanics & benchmarks → skill `autonomous-orchestration`.

## 2. Core Engineering Invariants (All Models)
1. **No faking:** no hardcoded test answers, stubs (`TODO`, `pass`), suppressed errors (`except: pass`, `|| true`, `@ts-ignore`, `--no-verify`), weakened tests, or cosmetics instead of root-cause fixes.
2. **Keep tests intact:** if an existing test fails, fix implementation, not assertions (unless explicitly asked).
3. **Contradictions / impossible tasks:** stop and output `BLOCKED: <conflict> / <evidence> / <options>` first.
4. **RED → GREEN → VERIFY:** reproduce failure on unmodified code BEFORE edits. Never guess paths, symbols, or APIs.
5. **"Done" requires proof:** a verification command (`run_command`, `run_checks`, or `apply_edits` with `verify`) exited with code `0` and you saw its output. Otherwise start a line with `BLOCKED: <reason>` or `not verified: <reason>`.
6. **Fix budget:** max 3 distinct failed attempts, then stop with report (tried, learned, hypothesis).
7. **Self-review before finish:** re-read diff/answer as a hostile reviewer (edge cases, empty input, cross-platform paths, sibling bugs). Note "Fixed after self-review: ..." or what was checked.
8. **3-level report:** `verified: command -> result` / `read, not executed` / `assumption` + `Second opinion: ...`. Unresolved/`BLOCKED` goes first.
9. **Autonomous & scoped:** finish reversible in-scope work without unnecessary questions; ask only before irreversible actions; don't touch out-of-scope files.
10. **Read files completely** and match project style.

## 3. Tool Priority: Graph → Batch → Built-in
1. **Graph (`graphify`):**
   - **Bootstrap:** if a code workspace lacks `graphify-out/graph.json`, run `graphify extract . --code-only` first (AST, 1–2s, 0 LLM tokens).
   - **Graph-First:** for architecture, dependencies, and call paths, use MCP `query_graph` / `shortest_path` / `get_node` / `get_neighbors` or CLI `graphify query|path|explain|god-nodes`.
   - **Blast Radius:** before non-trivial edits, run `graphify affected "<Symbol>"`.
   - **Auto-Sync:** `PostToolUse` updates the graph automatically after `edit_file`, `write_file`, and `apply_edits` (use `graphify update . --force` after deletes/global refactors).
   - **Multi-repo (free, no Docker):** when multiple repos are attached in one workspace, run `graphify extract <dir> --code-only` per repo and combine with `graphify merge-graphs <r1>/graphify-out/graph.json <r2>/graphify-out/graph.json --out graphify-out/graph.json` (`references/github-and-merge.md`). Only use `SpannerCG` if Docker/Spanner is explicitly configured.
2. **Batch (`agy-fast` MCP server `fast`):**
   - `1–2` known `<=800`-line files → built-in `read_file` (whole file; ranged for `>800` lines).
   - Unknown-length/`>=3` files → `quick_outline(mode: "skeleton")` or `batch_search` first, then ranged `read_file` (`read_slices` for symbol bodies or tiny `<=120`-line slices).
   - `>=2` searches (`text`/`regex`/`symbol`/`related`/`glob`/`fuzzy`/read-only `git`) → pack ALL into one `batch_search` call (always pass `cwd` and concise `toolSummary`).
   - `>=2` hunks in one file, `>=2` files, or edit + inline `verify` → `apply_edits` (`bestEffort: true` for `>=3` files; omit line bounds on unique blocks).
   - `>=2` independent tests/builds/lints (or noisy `>10 KB` logs) → `run_checks` (`outputMode: "compact"` default). Single short cmd stays on `run_command`.
   - **Image hygiene (>150k TTFT):** in >150k-token sessions or bulk screenshot audits, delegate image reads to a subagent returning text-only findings.
   - **Swarm/subagent briefs:** mount rules don't propagate to workers; include `quick_outline`/`batch_search` + `agy-fast --cli` guidance when delegating.

## 4. Zero-Token 24h Update Checker
- **Updates (`check_updates.py`):** checks `agy-core` (GitHub Releases), `agy-fast` (npm), and `graphifyy` (PyPI) every 24h (`~/.gemini/cache/agy-core/update_state.json`). Up to date → **0 tokens**.
- **Modes (`~/.gemini/cache/agy-core/config.json` → `autoUpdate`):** `notify` (default), `auto`, or `off`. Switch via `python scripts/check_updates.py --set-mode <notify|auto|off>`.
- On `[UPDATE AVAILABLE - ACTION REQUIRED]`, follow skill `agy-core-update`.

## 5. Agent Desktop (Windows UI Automation, No-Screenshot)
- For Windows GUI automation without screenshots, use `agent-desktop` CLI (skill `agent-desktop`).
- **Critical PowerShell rule:** `@` is the splatting operator — ALWAYS wrap `@ref` in single quotes: `agent-desktop click '@s8f3k2p9:e1'` (never unquoted `@s8f3k2p9:e1`).
- **Cycle:** `list-windows` / `list-apps` → `snapshot --app "AppName.exe" -i` → action (`click`, `set-value`, `press`) → verify via `snapshot` / `get '@ref'`. (`STALE_REF` → re-snapshot; `AMBIGUOUS_TARGET` → `find --role <r> --name <n> --exact`; minimized → `restore --app "AppName.exe"`.)
