#!/usr/bin/env python3
"""Zero-token 24h GitHub Releases update checker for agy-core.

Checks ``Twentis/agy-core`` (or ``githubRepo`` from config.json) at most once
every 24 hours and caches state in ``~/.gemini/cache/agy-core/update_state.json``.

Modes stored in ``~/.gemini/cache/agy-core/config.json`` (``autoUpdate``):
- ``notify`` (default): emit a single concise notice per new release version.
- ``auto``: emit a single auto-update instruction per new release version.
- ``off``: skip all checks and return ``None`` (0 tokens, 0 network calls).

When up to date (or already notified for this version), returns ``None`` (0 tokens).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CACHE_DIR = Path.home() / ".gemini" / "cache" / "agy-core"
DEFAULT_CACHE_PATH = CACHE_DIR / "update_state.json"
DEFAULT_CONFIG_PATH = CACHE_DIR / "config.json"
DEFAULT_TTL_SECONDS = 24 * 60 * 60  # 24 hours
DEFAULT_TIMEOUT_SECONDS = 3
UPDATE_MARKER = "[UPDATE AVAILABLE - ACTION REQUIRED]"
VALID_MODES = ("notify", "auto", "off")
DEFAULT_GITHUB_REPO = "Twentis/agy-core"

PLUGIN_JSON = Path(__file__).resolve().parent.parent / "plugin.json"


def _github_release_url(repo: str) -> str:
    return f"https://api.github.com/repos/{repo.strip('/')}/releases/latest"


def _parse_version(ver: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or ""))]
    return tuple(nums) if nums else (0,)


def is_newer(latest: str | None, current: str | None) -> bool:
    if not latest or not current:
        return False
    return _parse_version(latest) > _parse_version(current)


def load_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict:
    try:
        if config_path.exists():
            data = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_config(cfg: dict, config_path: Path = DEFAULT_CONFIG_PATH) -> None:
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def get_update_mode(config_path: Path = DEFAULT_CONFIG_PATH) -> str:
    cfg = load_config(config_path)
    mode = str(cfg.get("autoUpdate") or "notify").strip().lower()
    return mode if mode in VALID_MODES else "notify"


def set_update_mode(mode: str, config_path: Path = DEFAULT_CONFIG_PATH) -> str:
    normalized = str(mode or "").strip().lower()
    if normalized not in VALID_MODES:
        raise ValueError(f"Invalid update mode '{mode}'. Expected one of: {', '.join(VALID_MODES)}")
    cfg = load_config(config_path)
    cfg["autoUpdate"] = normalized
    save_config(cfg, config_path)
    return normalized


def get_github_repo(config_path: Path = DEFAULT_CONFIG_PATH) -> str:
    cfg = load_config(config_path)
    repo = str(cfg.get("githubRepo") or DEFAULT_GITHUB_REPO).strip()
    return repo or DEFAULT_GITHUB_REPO


def get_installed_agy_core_version(plugin_json: Path = PLUGIN_JSON) -> str | None:
    try:
        if plugin_json.exists():
            data = json.loads(plugin_json.read_text(encoding="utf-8"))
            ver = str(data.get("version") or "").strip()
            return ver or None
    except Exception:
        pass
    return None


def _fetch_json(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> dict | None:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "agy-core-update-checker/1.0",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def fetch_latest_release(
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    github_repo: str | None = None,
) -> str | None:
    repo = github_repo or get_github_repo()
    gh_data = _fetch_json(_github_release_url(repo), timeout=timeout)
    if not isinstance(gh_data, dict):
        return None
    tag = str(gh_data.get("tag_name") or "").strip().lstrip("vV")
    return tag or None


def load_state(cache_path: Path = DEFAULT_CACHE_PATH) -> dict:
    try:
        if cache_path.exists():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_state(state: dict, cache_path: Path = DEFAULT_CACHE_PATH) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def compute_updates(installed: str | None, latest: str | None) -> list[dict[str, str]]:
    if installed and latest and is_newer(latest, installed):
        return [{"package": "agy-core", "current": installed, "latest": latest}]
    return []


def _updates_signature(updates: list[dict[str, str]]) -> str:
    if not updates:
        return ""
    return ",".join(sorted(f"{u.get('package', '')}@{u.get('latest', '')}" for u in updates))


def acknowledge_updates(
    cache_path: Path = DEFAULT_CACHE_PATH,
    signature: str | None = None,
) -> dict:
    state = load_state(cache_path)
    sig = signature if signature is not None else _updates_signature(state.get("updates") or [])
    state["notifiedSignature"] = sig
    save_state(state, cache_path)
    return state


def check_and_cache(
    cache_path: Path = DEFAULT_CACHE_PATH,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    force: bool = False,
    now_ts: float | None = None,
    installed_override: str | None = None,
    latest_fetcher=fetch_latest_release,
) -> dict:
    now = time.time() if now_ts is None else now_ts
    state = load_state(cache_path)
    last_checked = float(state.get("lastChecked", 0) or 0)
    installed = installed_override if installed_override is not None else get_installed_agy_core_version()

    if not force and last_checked > 0 and (now - last_checked) < ttl_seconds:
        cached_latest = state.get("latest") if isinstance(state.get("latest"), str) else None
        state["installed"] = installed
        state["updates"] = compute_updates(installed, cached_latest)
        return state

    fetched = latest_fetcher()
    prev_latest = state.get("latest") if isinstance(state.get("latest"), str) else None
    latest = fetched or prev_latest
    updates = compute_updates(installed, latest)
    prev_sig = state.get("notifiedSignature", "")
    new_sig = _updates_signature(updates)
    new_state = {
        "lastChecked": now,
        "installed": installed,
        "latest": latest,
        "updates": updates,
        "notifiedSignature": prev_sig if (prev_sig and prev_sig == new_sig) else "",
    }
    save_state(new_state, cache_path)
    return new_state


def format_update_notice(
    updates: list[dict[str, str]],
    mode: str = "notify",
) -> str | None:
    if not updates or mode == "off":
        return None
    summary = ", ".join(f"{u['package']} {u['current']} -> {u['latest']}" for u in updates)
    if mode == "auto":
        return (
            f"{UPDATE_MARKER}: Newer agy-core release detected ({summary}). "
            "Update mode is `auto`: read skill `agy-core-update`, update from GitHub Releases, "
            "run `agy plugin validate --strict` and pytest, refresh check_updates.py cache, and report concisely."
        )
    return (
        f"{UPDATE_MARKER}: Newer agy-core release detected ({summary}). "
        "Update mode is `notify`: briefly inform the user and offer to run the `agy-core-update` workflow."
    )


def get_update_notice(
    cache_path: Path = DEFAULT_CACHE_PATH,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> str | None:
    mode = get_update_mode(config_path)
    if mode == "off":
        return None
    state = check_and_cache(cache_path=cache_path, ttl_seconds=ttl_seconds, force=False)
    updates = state.get("updates") or []
    if not updates:
        return None
    sig = _updates_signature(updates)
    if sig and state.get("notifiedSignature") == sig:
        return None
    notice = format_update_notice(updates, mode=mode)
    if notice and sig:
        acknowledge_updates(cache_path=cache_path, signature=sig)
    return notice


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-token 24h GitHub Releases updater for agy-core")
    parser.add_argument("--status", action="store_true", help="Show cached status without network calls")
    parser.add_argument("--check-now", action="store_true", help="Force live GitHub release check and refresh cache")
    parser.add_argument("--set-mode", choices=VALID_MODES, help="Set autoUpdate mode (notify, auto, off)")
    parser.add_argument("--ack", action="store_true", help="Acknowledge current release to silence repeated notices")
    parser.add_argument("--reset", action="store_true", help="Delete local update cache")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    if args.set_mode:
        new_mode = set_update_mode(args.set_mode)
        print(json.dumps({"autoUpdate": new_mode}) if args.json else f"autoUpdate mode set to: {new_mode}")
        return

    if args.ack:
        state = acknowledge_updates()
        print(json.dumps({"acknowledged": state.get("notifiedSignature", "")}) if args.json else f"Acknowledged: {state.get('notifiedSignature') or 'none'}")
        return

    if args.reset:
        if DEFAULT_CACHE_PATH.exists():
            DEFAULT_CACHE_PATH.unlink()
        print("Cache reset." if not args.json else json.dumps({"reset": True}))
        return

    mode = get_update_mode()
    if args.status and not args.check_now:
        state = load_state()
        installed = get_installed_agy_core_version()
        latest = state.get("latest") if isinstance(state.get("latest"), str) else None
        out = {
            "cachePath": str(DEFAULT_CACHE_PATH),
            "autoUpdate": mode,
            "githubRepo": get_github_repo(),
            "lastChecked": state.get("lastChecked"),
            "installed": installed,
            "latest": latest,
            "updates": compute_updates(installed, latest),
        }
    else:
        out = check_and_cache(force=bool(args.check_now))
        out["autoUpdate"] = mode
        out["githubRepo"] = get_github_repo()

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    print(f"agy-core update status (cache: {DEFAULT_CACHE_PATH}):")
    print(f"  - Mode        : {mode} (notify | auto | off)")
    print(f"  - GitHub repo : {get_github_repo()}")
    lc = out.get("lastChecked")
    if lc:
        age_h = (time.time() - float(lc)) / 3600.0
        print(f"  - Last checked: {age_h:.1f}h ago (TTL: 24.0h)")
    else:
        print("  - Last checked: never")
    print(f"  - agy-core    : installed={out.get('installed') or '?'} | latest={out.get('latest') or '?'}")
    updates = out.get("updates") or []
    if updates and mode != "off":
        print("  - Updates     : " + ", ".join(f"{u['package']} {u['current']} -> {u['latest']}" for u in updates))
    else:
        print("  - Updates     : none (0 tokens injected)")


if __name__ == "__main__":
    main()
