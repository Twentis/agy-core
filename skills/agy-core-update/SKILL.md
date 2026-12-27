---
name: agy-core-update
description: Check and update agy-core (GitHub Releases) and its managed components (agy-fast, graphifyy). Use on demand when the user asks to check or update agy-core, or when PreInvocation injects `[UPDATE AVAILABLE - ACTION REQUIRED]`.
---

# agy-core Update Runbook

`agy-core` checks upstream versions at most once every 24 hours (`~/.gemini/cache/agy-core/update_state.json`) and injects **0 tokens** when everything is up to date (or when `autoUpdate` is `off`).

## 1. CLI Commands (`scripts/check_updates.py`)

```bash
# Inspect cached status (no network calls)
python scripts/check_updates.py --status

# Force live check right now (updates cache)
python scripts/check_updates.py --check-now

# Switch mode: notify (default) | on-restart | auto | off
python scripts/check_updates.py --set-mode notify
python scripts/check_updates.py --set-mode on-restart
python scripts/check_updates.py --set-mode auto
python scripts/check_updates.py --set-mode off

# Apply queued updates safely before MCP servers start (no-op if nothing pending)
python scripts/apply_updates.py --if-pending --no-block

# Wait for Antigravity/MCP processes to exit, then apply updates
python scripts/apply_updates.py --wait-and-restart

# Reset local cache
python scripts/check_updates.py --reset
```

## 2. Smart Update Procedure

1. **Do NOT blindly overwrite local `agy-core` configs.**
2. **Update the outdated component(s):**
   - For **`agy-core`** (GitHub Releases):
     Pull the latest release tag into `~/.gemini/config/plugins/agy-core`.
   - For **`agy-fast`** (npm):
     ```bash
     npx -y agy-fast@latest install --no-enable
     node ~/.gemini/config/plugins/agy-fast/scripts/install.mjs config --auto-update off
     ```
     Ensure `dist/mcp-server.mjs` and `dist/session-start.mjs` still exist.
   - For **`graphifyy`** (PyPI):
     ```bash
     python -m pip install -U graphifyy
     ```
     Verify `graphify --version` and `graphify-mcp` remain available.
3. **Verify compatibility:**
   - `agy plugin validate ~/.gemini/config/plugins/agy-core --strict`
   - `pytest ~/.gemini/config/plugins/agy-core/tests -v`
4. **Refresh cache after successful update:**
   ```bash
   python scripts/check_updates.py --check-now
   ```
5. **Report** old -> new version and validation output. If any check fails, stop and report `BLOCKED: <reason>`.

## 3. Optional Local Author Layer (`author/check_env_updates.py`)

If `author/check_env_updates.py` exists locally, it tracks `agy --version` and `agy models` and manages the built-in Orchestrator blocker:

```bash
python author/check_env_updates.py --status
python author/check_env_updates.py --check-now
python author/check_env_updates.py --accept
python author/check_env_updates.py --block-orchestrator
python author/check_env_updates.py --unblock-orchestrator
```
