---
name: agy-core-update
description: Check and update agy-core from GitHub Releases. Use on demand when the user asks to check or update agy-core, or when PreInvocation injects `[UPDATE AVAILABLE - ACTION REQUIRED]`.
---

# agy-core Update Runbook

`agy-core` checks its own GitHub Releases (`Twentis/agy-core`, or `githubRepo` in `~/.gemini/cache/agy-core/config.json`) at most once every 24 hours and injects **0 tokens** when up to date, already notified for that release, or set to `off`.

## 1. CLI Commands (`scripts/check_updates.py`)

```bash
# Inspect cached status (no network calls)
python scripts/check_updates.py --status

# Force live GitHub release check right now (updates cache)
python scripts/check_updates.py --check-now

# Switch mode: notify (default) | auto | off
python scripts/check_updates.py --set-mode notify
python scripts/check_updates.py --set-mode auto
python scripts/check_updates.py --set-mode off

# Acknowledge current release to silence repeated notices
python scripts/check_updates.py --ack

# Reset local cache
python scripts/check_updates.py --reset
```

## 2. Smart Update Procedure

1. **Do NOT blindly overwrite local `agy-core` configs.**
2. Pull the latest release tag from GitHub Releases into `~/.gemini/config/plugins/agy-core`.
3. Verify compatibility:
   - `agy plugin validate ~/.gemini/config/plugins/agy-core --strict`
   - `pytest ~/.gemini/config/plugins/agy-core/tests -v`
4. Refresh cache after successful update:
   ```bash
   python scripts/check_updates.py --check-now
   ```
5. Report old -> new version and validation output. If any check fails, stop and report `BLOCKED: <reason>`.
