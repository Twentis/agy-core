<p align="center">
  <img src="assets/logo.svg" alt="AGY Core" width="112" height="112" />
</p>

<h1 align="center">agy-core</h1>

<p align="center">
  Unified non-conflicting meta-plugin for Google Antigravity.<br/>
  Combines <strong>ROUTING-11 discipline</strong>, <strong>Stop Gate verification</strong>, <strong>Graphify AST code graph</strong>, <strong>agy-fast batched MCP tools</strong>, and a <strong>zero-token 24h GitHub updater</strong>.
</p>

---

## Before / After

| Without `agy-core` | With `agy-core` |
|---|---|
| `Carbon` / `Claude` reads files, greps, edits, and runs tests directly — burning heavy/weekly quota on routine work. | `PreToolUse` Orchestrator Guard denies direct hands-on calls in the main session and redirects them to `Helium` / `Hydrogen` subagents. |
| Agent edits code, checks `git status`, and claims "Done" without running tests. | `Stop` Gate blocks the turn until a real verification command exits `0` or the reply starts with `BLOCKED:` / `not verified:`. |
| Blind repeated greps across large repos and stale code maps after edits. | `PostToolUse` keeps `graphify-out/graph.json` synced (code-only, 3s debounce) and `agy-fast` batches searches/edits/checks. |
| Stuck agent keeps retrying the same broken approach in an echo chamber. | `PreInvocation` injects a single `[SECOND OPINION]` hint after 2 consecutive verification failures. |

## Features

- **ROUTING-11 Discipline (`rules/AGENTS.md` & `scripts/pre_invocation_unified.py`)**
  - Role-aware guards that protect weekly quotas and enforce parallel delegation when appropriate.
  - Lightweight 0-token path when no guard is required.
- **Stop Gate (`scripts/verify_completion_gate.py`)**
  - Ensures code/config edits are followed by a passing verification command (`exit code 0`) or an explicit `BLOCKED:` line.
- **Graphify Auto-Sync (`scripts/post_tool_hook.py` + MCP `graphify`)**
  - Keeps `graphify-out/graph.json` in sync after `edit_file`, `write_file`, and `agy-fast` `apply_edits`.
- **agy-fast Integration (`hooks.json` & `mcp_config.json`)**
  - Batched `batch_search`, `apply_edits`, `read_slices`, `quick_outline`, and `run_checks` tools with `SessionStart` snapshots.
- **Zero-Token 24h GitHub Updater (`scripts/check_updates.py` & `scripts/apply_updates.py`)**
  - Checks `agy-core` (GitHub Releases), `agy-fast` (npm), and `graphifyy` (PyPI) at most once every 24 hours.
  - Injects **0 tokens** when up to date (or when mode is `off`).
  - Supports four modes: `notify` (default), `on-restart` (queues updates and applies them before MCP servers lock files on Windows via `apply_updates.py --if-pending`), `auto`, and `off`.
- **Hard `PreToolUse` Orchestrator Guard (`scripts/pre_tool_guard.py`)**
  - Enforces Strict Orchestrator mode on `Carbon` and `Claude` by denying direct hands-on tool calls in the main session (configurable via `strictOrchestratorGuard` in `config.json`).
- **Smart `PostToolUse` Sync, `Second Opinion` Auto-Hint, & Diagnostics**
  - `post_tool_hook.py` skips doc-only files and debounces `graphify update` per workspace (3s).
  - `pre_invocation_unified.py` suggests a cross-family Second Opinion after 2 consecutive failed checks.
  - `verify_completion_gate.py` auto-logs delegation outcomes into `orchestration_notes.json`.
  - `scripts/doctor.py` verifies `node`, `agy`, `agy-fast`, `graphify`, `graphify-mcp`, and cache health.

## Quick Start

### Option A: Install via Antigravity Chat (Easiest)

Paste this into any Antigravity chat:

> Install the plugin from https://github.com/Twentis/agy-core, run `scripts/doctor.py`, and enable it.

### Option B: Manual CLI (3 Commands)

```bash
git clone https://github.com/Twentis/agy-core.git
agy plugin install ./agy-core && agy plugin enable agy-core
python agy-core/scripts/doctor.py
```

### Dependencies (for Graphify & agy-fast features)

Tested versions are pinned below so an upstream release cannot unexpectedly break hooks or MCP schemas:

```bash
npx -y agy-fast@0.4.0 install --no-enable
node ~/.gemini/config/plugins/agy-fast/scripts/install.mjs config --auto-update off
python -m pip install "graphifyy[mcp]==0.9.109"
```

### Verify

```bash
agy plugin validate ~/.gemini/config/plugins/agy-core --strict
pytest ~/.gemini/config/plugins/agy-core/tests -v
```

## Updater Configuration

Settings are stored in `~/.gemini/cache/agy-core/config.json`:

```json
{
  "autoUpdate": "notify",
  "githubRepo": "Twentis/agy-core"
}
```

> **Security note on `auto` mode:** Because `agy-core` runs local lifecycle hooks (`PreInvocation`, `PreToolUse`, `PostToolUse`, `Stop`), `auto` mode instructs the agent to pull and apply upstream updates without manual diff review. Keep the default **`notify`** mode unless you explicitly accept that trade-off (or use **`off`** for zero network calls).

### CLI Commands

```bash
# Show cached status (no network calls)
python scripts/check_updates.py --status

# Force live check right now
python scripts/check_updates.py --check-now

# Switch updater mode: notify | on-restart | auto | off
python scripts/check_updates.py --set-mode notify
python scripts/check_updates.py --set-mode on-restart
python scripts/check_updates.py --set-mode auto
python scripts/check_updates.py --set-mode off

# Apply queued updates safely (fast no-op if nothing pending)
python scripts/apply_updates.py --if-pending --no-block

# Wait for Antigravity/MCP processes to exit, apply updates, and optionally relaunch
python scripts/apply_updates.py --wait-and-restart

# Reset local cache
python scripts/check_updates.py --reset
```

## Public vs Local Author Layer

This repository is the clean **Public** edition (no personal paths or private bridges).
Optional author-only scripts (such as local harness/model snapshot diffing in `author/check_env_updates.py`) are excluded via `.gitignore` and loaded gracefully by `pre_invocation_unified.py` only if present locally.
