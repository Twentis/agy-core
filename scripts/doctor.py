#!/usr/bin/env python3
"""Diagnostic health check for agy-core and its managed dependencies."""

from __future__ import annotations

import importlib.metadata
import json
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = SCRIPT_DIR.parent
CACHE_DIR = Path.home() / ".gemini" / "cache" / "agy-core"
AUTHOR_CHECKER = PLUGIN_DIR / "author" / "check_env_updates.py"


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return None


def _check_cache_writable(cache_dir: Path = CACHE_DIR) -> bool:
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        probe = cache_dir / ".doctor_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _load_json(path: Path) -> dict:
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def run_diagnostics() -> dict:
    agy_fast_dist = Path.home() / ".gemini" / "config" / "plugins" / "agy-fast" / "dist"
    plugin_meta = _load_json(PLUGIN_DIR / "plugin.json")
    cfg = _load_json(CACHE_DIR / "config.json")
    notes_path = CACHE_DIR / "orchestration_notes.json"
    notes_count = 0
    if notes_path.exists():
        try:
            loaded = json.loads(notes_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                notes_count = len(loaded)
        except Exception:
            pass

    checks = {
        "agy-core": {"ok": bool(plugin_meta.get("version")), "detail": plugin_meta.get("version") or "missing"},
        "python": {"ok": True, "detail": sys.version.split()[0]},
        "node": {"ok": shutil.which("node") is not None, "detail": shutil.which("node") or "missing"},
        "agy": {"ok": shutil.which("agy") is not None, "detail": shutil.which("agy") or "missing"},
        "agy-fast-mcp": {"ok": (agy_fast_dist / "mcp-server.mjs").is_file(), "detail": str(agy_fast_dist / "mcp-server.mjs")},
        "agy-fast-session": {"ok": (agy_fast_dist / "session-start.mjs").is_file(), "detail": str(agy_fast_dist / "session-start.mjs")},
        "graphify": {"ok": shutil.which("graphify") is not None, "detail": _pkg_version("graphifyy") or (shutil.which("graphify") or "missing")},
        "graphify-mcp": {"ok": shutil.which("graphify-mcp") is not None, "detail": shutil.which("graphify-mcp") or "missing"},
        "cache-writable": {"ok": _check_cache_writable(), "detail": str(CACHE_DIR)},
        "author-layer": {"ok": True, "detail": "installed" if AUTHOR_CHECKER.is_file() else "public-only (not installed)"},
    }
    return {
        "ok": all(c["ok"] for c in checks.values()),
        "autoUpdate": cfg.get("autoUpdate", "notify"),
        "strictOrchestratorGuard": cfg.get("strictOrchestratorGuard", True),
        "orchestrationNotes": notes_count,
        "checks": checks,
    }


def main() -> None:
    report = run_diagnostics()
    if "--json" in sys.argv[1:]:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        sys.exit(0 if report["ok"] else 1)

    print("agy-core doctor:")
    for name, info in report["checks"].items():
        status = "OK" if info["ok"] else "MISSING"
        print(f"  [{status:<7}] {name:<18} {info['detail']}")
    print(f"  autoUpdate              : {report['autoUpdate']}")
    print(f"  strictOrchestratorGuard : {report['strictOrchestratorGuard']}")
    print(f"  orchestrationNotes      : {report['orchestrationNotes']}")
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
