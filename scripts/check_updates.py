#!/usr/bin/env python3
"""Zero-token 24h update checker for agy-core and its managed components.

Checks upstream registries at most once every 24 hours and caches results in
``~/.gemini/cache/agy-core/update_state.json``.
Supports four updater modes stored in ``~/.gemini/cache/agy-core/config.json``:
- ``notify`` (default): inject a concise notice when a newer version is found.
- ``on-restart``: queue updates and apply them safely on next launch via ``scripts/apply_updates.py --if-pending`` (avoids Windows MCP file locks).
- ``auto``: inject an auto-update action notice when a newer version is found.
- ``off``: skip all checks and return ``None`` (0 tokens, 0 network calls).

When up to date (or offline with no cached updates), returns ``None`` (0 tokens).
"""

from __future__ import annotations

import argparse
import importlib.metadata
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
VALID_MODES = ("notify", "on-restart", "auto", "off")
DEFAULT_GITHUB_REPO = "Twentis/agy-core"

PLUGIN_JSON = Path(__file__).resolve().parent.parent / "plugin.json"
AGY_FAST_PLUGIN_JSON = Path.home() / ".gemini" / "config" / "plugins" / "agy-fast" / "plugin.json"
NPM_AGY_FAST_URL = "https://registry.npmjs.org/agy-fast/latest"
PYPI_GRAPHIFYY_URL = "https://pypi.org/pypi/graphifyy/json"


def _github_release_url(repo: str) -> str:
    return f"https://api.github.com/repos/{repo.strip('/')}/releases/latest"


def _parse_version(ver: str) -> tuple[int, ...]:
    """Extract numeric version tuple for safe comparison (handles e.g. 'v0.9.112-rc1')."""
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


def get_installed_agy_fast_version(plugin_json: Path = AGY_FAST_PLUGIN_JSON) -> str | None:
    try:
        if plugin_json.exists():
            data = json.loads(plugin_json.read_text(encoding="utf-8"))
            ver = str(data.get("version") or "").strip()
            return ver or None
    except Exception:
        pass
    return None


def get_installed_graphify_version() -> str | None:
    try:
        return importlib.metadata.version("graphifyy")
    except Exception:
        return None


def _fetch_json(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> dict | None:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "agy-core-update-checker/1.0",
                "Accept": "application/vnd.github+json" if "api.github.com" in url else "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def fetch_latest_versions(
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    github_repo: str | None = None,
) -> dict[str, str | None]:
    npm_data = _fetch_json(NPM_AGY_FAST_URL, timeout=timeout)
    pypi_data = _fetch_json(PYPI_GRAPHIFYY_URL, timeout=timeout)
    repo = github_repo or get_github_repo()
    gh_data = _fetch_json(_github_release_url(repo), timeout=timeout)
    tag = str(gh_data.get("tag_name") or "").strip().lstrip("vV") if isinstance(gh_data, dict) else ""
    return {
        "agy-core": tag or None,
        "agy-fast": str(npm_data.get("version")).strip() if isinstance(npm_data, dict) and npm_data.get("version") else None,
        "graphifyy": (
            str((pypi_data.get("info") or {}).get("version")).strip()
            if isinstance(pypi_data, dict) and (pypi_data.get("info") or {}).get("version")
            else None
        ),
    }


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


def compute_updates(
    installed: dict[str, str | None],
    latest: dict[str, str | None],
) -> list[dict[str, str]]:
    updates: list[dict[str, str]] = []
    for pkg in ("agy-core", "agy-fast", "graphifyy"):
        cur = installed.get(pkg)
        lat = latest.get(pkg)
        if cur and lat and is_newer(lat, cur):
            updates.append({"package": pkg, "current": cur, "latest": lat})
    return updates


def check_and_cache(
    cache_path: Path = DEFAULT_CACHE_PATH,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    force: bool = False,
    now_ts: float | None = None,
    installed_override: dict[str, str | None] | None = None,
    latest_fetcher=fetch_latest_versions,
) -> dict:
    now = time.time() if now_ts is None else now_ts
    state = load_state(cache_path)
    last_checked = float(state.get("lastChecked", 0) or 0)

    installed = (
        installed_override
        if installed_override is not None
        else {
            "agy-core": get_installed_agy_core_version(),
            "agy-fast": get_installed_agy_fast_version(),
            "graphifyy": get_installed_graphify_version(),
        }
    )

    if not force and last_checked > 0 and (now - last_checked) < ttl_seconds:
        # Still within 24h TTL: recompute against *current* installed versions so
        # once the user/agent finishes updating, the notice immediately clears (0 tokens).
        cached_latest = state.get("latest") if isinstance(state.get("latest"), dict) else {}
        state["installed"] = installed
        state["updates"] = compute_updates(installed, cached_latest)
        return state

    fetched = latest_fetcher()
    prev_latest = state.get("latest") if isinstance(state.get("latest"), dict) else {}
    merged_latest = {
        "agy-core": fetched.get("agy-core") or prev_latest.get("agy-core"),
        "agy-fast": fetched.get("agy-fast") or prev_latest.get("agy-fast"),
        "graphifyy": fetched.get("graphifyy") or prev_latest.get("graphifyy"),
    }
    updates = compute_updates(installed, merged_latest)
    prev_sig = state.get("notifiedSignature", "")
    new_sig = _updates_signature(updates)
    new_state = {
        "lastChecked": now,
        "installed": installed,
        "latest": merged_latest,
        "updates": updates,
        "notifiedSignature": prev_sig if (prev_sig and prev_sig == new_sig) else "",
    }
    save_state(new_state, cache_path)
    return new_state


def _updates_signature(updates: list[dict[str, str]]) -> str:
    """Stable identifier for the exact set of pending (package, latest) updates."""
    if not updates:
        return ""
    items = sorted(f"{u.get('package', '')}@{u.get('latest', '')}" for u in updates)
    return ",".join(items)


def acknowledge_updates(
    cache_path: Path = DEFAULT_CACHE_PATH,
    signature: str | None = None,
) -> dict:
    """Mark the current pending update set as already notified/handled (0 tokens)."""
    state = load_state(cache_path)
    sig = signature if signature is not None else _updates_signature(state.get("updates") or [])
    state["notifiedSignature"] = sig
    save_state(state, cache_path)
    return state


def format_update_notice(
    updates: list[dict[str, str]],
    mode: str = "notify",
) -> str | None:
    if not updates or mode in ("off", "on-restart"):
        return None
    parts = [f"{u['package']} {u['current']} -> {u['latest']}" for u in updates]
    summary = ", ".join(parts)
    if mode == "auto":
        return (
            f"{UPDATE_MARKER}: Newer upstream versions detected ({summary}). "
            "Update mode is `auto`: perform a smart update on this turn without asking "
            "(read skill `agy-core-update`, keep upstream autoUpdate=off, "
            "run `agy plugin validate --strict` and pytest, refresh check_updates.py cache, and report concisely)."
        )
    return (
        f"{UPDATE_MARKER}: Newer upstream versions detected ({summary}). "
        "Update mode is `notify`: briefly inform the user about the available update(s) "
        "and offer to run the `agy-core-update` workflow."
    )


def get_update_notice(
    cache_path: Path = DEFAULT_CACHE_PATH,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> str | None:
    mode = get_update_mode(config_path)
    if mode in ("off", "on-restart"):
        # on-restart stays completely silent in chat (0 tokens); updates apply on next launch.
        return None
    state = check_and_cache(cache_path=cache_path, ttl_seconds=ttl_seconds, force=False)
    updates = state.get("updates") or []
    if not updates:
        return None
    sig = _updates_signature(updates)
    if sig and state.get("notifiedSignature") == sig:
        # Already emitted once for this exact version set -> 0 tokens on subsequent turns.
        return None
    notice = format_update_notice(updates, mode=mode)
    if notice and sig:
        acknowledge_updates(cache_path=cache_path, signature=sig)
    return notice


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-token 24h update checker for agy-core")
    parser.add_argument("--status", action="store_true", help="Show cached status without network calls")
    parser.add_argument("--check-now", action="store_true", help="Force live registry check and refresh cache")
    parser.add_argument("--set-mode", choices=VALID_MODES, help="Set autoUpdate mode (notify, on-restart, auto, off)")
    parser.add_argument("--ack", action="store_true", help="Acknowledge current pending updates to silence repeated notices")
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
        installed = {
            "agy-core": get_installed_agy_core_version(),
            "agy-fast": get_installed_agy_fast_version(),
            "graphifyy": get_installed_graphify_version(),
        }
        latest = state.get("latest") if isinstance(state.get("latest"), dict) else {}
        updates = compute_updates(installed, latest)
        out = {
            "cachePath": str(DEFAULT_CACHE_PATH),
            "autoUpdate": mode,
            "githubRepo": get_github_repo(),
            "lastChecked": state.get("lastChecked"),
            "installed": installed,
            "latest": latest,
            "updates": updates,
        }
    else:
        out = check_and_cache(force=bool(args.check_now))
        out["autoUpdate"] = mode
        out["githubRepo"] = get_github_repo()

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    print(f"agy-core update status (cache: {DEFAULT_CACHE_PATH}):")
    print(f"  - Mode        : {mode} (notify | on-restart | auto | off)")
    print(f"  - GitHub repo : {get_github_repo()}")
    lc = out.get("lastChecked")
    if lc:
        age_h = (time.time() - float(lc)) / 3600.0
        print(f"  - Last checked: {age_h:.1f}h ago (TTL: 24.0h)")
    else:
        print("  - Last checked: never")
    inst = out.get("installed") or {}
    lat = out.get("latest") or {}
    for pkg in ("agy-core", "agy-fast", "graphifyy"):
        print(f"  - {pkg:<10}: installed={inst.get(pkg) or '?'} | latest={lat.get(pkg) or '?'}")
    updates = out.get("updates") or []
    if updates and mode != "off":
        print("  - Updates     : " + ", ".join(f"{u['package']} {u['current']} -> {u['latest']}" for u in updates))
    else:
        print("  - Updates     : none (0 tokens injected)")


if __name__ == "__main__":
    main()
