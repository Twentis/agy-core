#!/usr/bin/env python3
"""Safe restart-time updater for agy-core and its managed MCP dependencies.

Why this exists:
On Windows, live updates of ``agy-fast`` and ``graphifyy`` fail because running
MCP servers (``node.exe`` holding ``mcp-server.mjs`` and ``graphify-mcp.exe``)
lock the files on disk.

Modes:
- ``--if-pending``: fast no-op (<10ms) unless ``update_state.json`` has pending
  updates and ``autoUpdate`` is ``on-restart`` (or ``auto``). Intended to run
  from a launcher script *before* Antigravity starts.
- ``--now``: apply pending updates immediately (still checks lock & processes).
- ``--wait-and-restart``: wait for Antigravity / MCP processes to exit, apply
  updates, and optionally run ``--restart-cmd``.
- ``--no-block``: always exit with code 0 after logging errors so a launcher
  never blocks Antigravity startup.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import check_updates  # noqa: E402

CACHE_DIR = check_updates.CACHE_DIR
DEFAULT_LOCK_PATH = CACHE_DIR / "update.lock"
DEFAULT_LOG_PATH = CACHE_DIR / "update.log"
LOCK_STALE_SECONDS = 10 * 60  # 10 minutes
AGY_FAST_DIR = Path.home() / ".gemini" / "config" / "plugins" / "agy-fast"


def _log(msg: str, log_path: Path = DEFAULT_LOG_PATH) -> None:
    ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def acquire_lock(
    lock_path: Path = DEFAULT_LOCK_PATH,
    stale_seconds: int = LOCK_STALE_SECONDS,
    now_ts: float | None = None,
) -> bool:
    """Acquire an atomic lock file, reclaiming it if older than stale_seconds."""
    now = time.time() if now_ts is None else now_ts
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "ts": now}, f)
            return True
        except FileExistsError:
            try:
                raw = json.loads(lock_path.read_text(encoding="utf-8"))
                age = now - float(raw.get("ts", 0) or 0)
            except Exception:
                try:
                    age = now - lock_path.stat().st_mtime
                except Exception:
                    age = 0.0
            if age > stale_seconds:
                try:
                    lock_path.unlink()
                    continue
                except Exception:
                    return False
            return False
        except Exception:
            return False
    return False


def release_lock(lock_path: Path = DEFAULT_LOCK_PATH) -> None:
    try:
        lock_path.unlink(missing_ok=True)
    except Exception:
        pass


def resolve_graphify_python(exe_path: str | None = None) -> str:
    """Find the Python interpreter that owns ``graphify-mcp`` / ``graphify``.

    Handles machines with multiple Python installations (e.g., Python 3.10 and
    Python 3.11) where bare ``python`` may not be the environment holding
    ``graphifyy``.
    """
    target = exe_path or shutil.which("graphify-mcp") or shutil.which("graphify")
    if target:
        scripts_dir = Path(target).resolve().parent
        candidates = (
            [scripts_dir.parent / "python.exe", scripts_dir / "python.exe"]
            if os.name == "nt"
            else [scripts_dir / "python3", scripts_dir / "python", scripts_dir.parent / "bin" / "python3"]
        )
        for cand in candidates:
            if cand.is_file():
                return str(cand)
    return sys.executable


def is_process_running(image_name: str) -> bool:
    """Return True if a process matching image_name is currently running."""
    try:
        if os.name == "nt":
            proc = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                check=False,
            )
            return image_name.lower() in (proc.stdout or "").lower()
        name_no_ext = image_name[:-4] if image_name.lower().endswith(".exe") else image_name
        proc = subprocess.run(
            ["pgrep", "-ix", name_no_ext],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def is_clean_git_repo(repo_dir: Path) -> bool:
    """Return True only if repo_dir is a git checkout with no uncommitted changes."""
    if not (repo_dir / ".git").exists():
        return False
    git_bin = shutil.which("git")
    if not git_bin:
        return False
    try:
        proc = subprocess.run(
            [git_bin, "-C", str(repo_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        return proc.returncode == 0 and not (proc.stdout or "").strip()
    except Exception:
        return False


def build_update_commands(
    updates: list[dict[str, str]],
    plugin_dir: Path = PLUGIN_DIR,
    agy_fast_dir: Path = AGY_FAST_DIR,
    graphify_python: str | None = None,
) -> list[tuple[str, list[str]]]:
    """Build ordered (label, argv) update steps for the given pending updates."""
    pkgs = {u.get("package"): u.get("latest") for u in updates if u.get("package")}
    cmds: list[tuple[str, list[str]]] = []

    if "agy-fast" in pkgs:
        npx_bin = (shutil.which("npx.cmd") if os.name == "nt" else None) or shutil.which("npx") or "npx"
        node_bin = shutil.which("node") or "node"
        target_ver = pkgs["agy-fast"] or "latest"
        cmds.append(("agy-fast install", [npx_bin, "-y", f"agy-fast@{target_ver}", "install", "--no-enable"]))
        install_mjs = agy_fast_dir / "scripts" / "install.mjs"
        cmds.append(("agy-fast auto-update off", [node_bin, str(install_mjs), "config", "--auto-update", "off"]))

    if "graphifyy" in pkgs:
        py_bin = graphify_python or resolve_graphify_python()
        cmds.append(("graphifyy upgrade", [py_bin, "-m", "pip", "install", "-U", "graphifyy[mcp]"]))

    if "agy-core" in pkgs:
        if is_clean_git_repo(plugin_dir):
            git_bin = shutil.which("git") or "git"
            cmds.append(("agy-core git pull", [git_bin, "-C", str(plugin_dir), "pull", "--ff-only"]))

    return cmds


def _run_step(label: str, argv: list[str], log_path: Path, timeout: int = 180) -> bool:
    _log(f"Running {label}: {' '.join(argv)}", log_path)
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        if proc.returncode == 0:
            _log(f"OK: {label}", log_path)
            return True
        snippet = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[-600:]
        _log(f"FAIL ({proc.returncode}): {label} :: {snippet}", log_path)
        return False
    except Exception as exc:
        _log(f"ERROR: {label} :: {exc}", log_path)
        return False


def wait_for_processes_exit(
    names: tuple[str, ...] = ("Antigravity.exe", "graphify-mcp.exe"),
    timeout_seconds: int = 120,
    log_path: Path = DEFAULT_LOG_PATH,
) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        active = [n for n in names if is_process_running(n)]
        if not active:
            return True
        _log(f"Waiting for processes to exit: {', '.join(active)}", log_path)
        time.sleep(2)
    return not any(is_process_running(n) for n in names)


def apply_pending_updates(
    if_pending: bool = True,
    wait_exit: bool = False,
    restart_cmd: str | None = None,
    cache_path: Path = check_updates.DEFAULT_CACHE_PATH,
    config_path: Path = check_updates.DEFAULT_CONFIG_PATH,
    lock_path: Path = DEFAULT_LOCK_PATH,
    log_path: Path = DEFAULT_LOG_PATH,
) -> int:
    mode = check_updates.get_update_mode(config_path)
    if if_pending and mode not in ("on-restart", "auto"):
        return 0

    state = check_updates.load_state(cache_path)
    updates = state.get("updates") or []
    if if_pending and not updates:
        return 0

    if not updates:
        _log("No pending updates in cache.", log_path)
        return 0

    if not acquire_lock(lock_path):
        _log("Another update process holds update.lock; skipping.", log_path)
        return 0

    try:
        if wait_exit:
            if not wait_for_processes_exit(log_path=log_path):
                _log("Timed out waiting for Antigravity/MCP processes to exit; aborting safely.", log_path)
                return 1
        elif is_process_running("graphify-mcp.exe") and any(u.get("package") == "graphifyy" for u in updates):
            _log("graphify-mcp.exe is still running; deferring updates until next clean restart.", log_path)
            return 1

        summary = ", ".join(f"{u['package']} {u['current']}->{u['latest']}" for u in updates)
        _log(f"Applying pending updates: {summary}", log_path)

        cmds = build_update_commands(updates)
        if not cmds:
            _log("No applicable update commands (e.g., agy-core has local edits).", log_path)
            return 0

        all_ok = True
        for label, argv in cmds:
            if not _run_step(label, argv, log_path):
                all_ok = False

        # Validate plugin integrity after updates
        agy_bin = shutil.which("agy")
        if agy_bin:
            if not _run_step("agy plugin validate --strict", [agy_bin, "plugin", "validate", str(PLUGIN_DIR), "--strict"], log_path, timeout=30):
                all_ok = False

        # Refresh update cache so cleared updates stop triggering notices
        try:
            refreshed = check_updates.check_and_cache(cache_path=cache_path, force=True)
            _log(f"Cache refreshed; remaining updates: {len(refreshed.get('updates') or [])}", log_path)
        except Exception as exc:
            _log(f"Cache refresh failed: {exc}", log_path)

        if restart_cmd:
            _log(f"Launching restart command: {restart_cmd}", log_path)
            try:
                kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL, "close_fds": True}
                if sys.platform == "win32":
                    kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                subprocess.Popen(restart_cmd, shell=True, **kwargs)
            except Exception as exc:
                _log(f"Restart command failed: {exc}", log_path)

        return 0 if all_ok else 1
    finally:
        release_lock(lock_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Safe restart-time updater for agy-core")
    parser.add_argument("--if-pending", action="store_true", help="Fast no-op unless updates are queued and mode is on-restart/auto")
    parser.add_argument("--now", action="store_true", help="Apply pending updates immediately")
    parser.add_argument("--wait-and-restart", action="store_true", help="Wait for Antigravity/MCP processes to exit before applying")
    parser.add_argument("--restart-cmd", default=None, help="Optional command to run after updates finish")
    parser.add_argument("--no-block", action="store_true", help="Always exit 0 after logging errors (safe for launchers)")
    args = parser.parse_args()

    rc = apply_pending_updates(
        if_pending=bool(args.if_pending and not args.now and not args.wait_and_restart),
        wait_exit=bool(args.wait_and_restart),
        restart_cmd=args.restart_cmd,
    )
    sys.exit(0 if args.no_block else rc)


if __name__ == "__main__":
    main()
