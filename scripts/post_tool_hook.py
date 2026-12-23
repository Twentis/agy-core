#!/usr/bin/env python3
"""Unified PostToolUse Hook for agy-core.

Keeps ``graphify-out/graph.json`` in sync after code edits made via built-in
``edit_file`` / ``write_file`` OR batched ``agy-fast`` ``apply_edits``.
Skips doc-only/non-code files and debounces updates per workspace (3s window).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEBOUNCE_SECONDS = 3.0
DEBOUNCE_DIR = Path.home() / ".gemini" / "cache" / "agy-core" / "graph_debounce"

CODE_EXTENSIONS = frozenset(
    {
        ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
        ".go", ".rs", ".java", ".kt", ".scala",
        ".c", ".cpp", ".h", ".hpp", ".cs",
        ".php", ".rb", ".swift", ".lua", ".sh", ".ps1", ".sql",
    }
)


def find_workspace_dir(ctx: dict) -> Path | None:
    for p in ctx.get("workspacePaths") or []:
        if p and Path(p).is_dir():
            return Path(p)
    cwd = Path.cwd()
    return cwd if cwd.is_dir() else None


def extract_edited_paths(ctx: dict) -> list[str]:
    args = ctx.get("toolInput") or ctx.get("toolArgs") or ctx.get("args") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            return []
    if not isinstance(args, dict):
        return []
    paths: list[str] = []
    if args.get("Path"):
        paths.append(str(args["Path"]))
    if args.get("path"):
        paths.append(str(args["path"]))
    edits = args.get("edits")
    if isinstance(edits, str):
        try:
            edits = json.loads(edits)
        except Exception:
            edits = None
    if isinstance(edits, list):
        for item in edits:
            if isinstance(item, dict) and item.get("path"):
                paths.append(str(item["path"]))
    return paths


def should_sync_graph(ctx: dict) -> bool:
    paths = extract_edited_paths(ctx)
    if not paths:
        # Unknown payload shape -> preserve safe sync behavior
        return True
    return any(Path(p.strip("\"'")).suffix.lower() in CODE_EXTENSIONS for p in paths)


def _debounce_hit(ws_dir: Path, debounce_dir: Path = DEBOUNCE_DIR, now_ts: float | None = None) -> bool:
    now = time.time() if now_ts is None else now_ts
    key = hashlib.sha1(str(ws_dir.resolve()).lower().encode("utf-8")).hexdigest()[:12]
    marker = debounce_dir / f"{key}.stamp"
    try:
        if marker.exists():
            last = float(marker.read_text(encoding="utf-8").strip() or 0)
            if (now - last) < DEBOUNCE_SECONDS:
                return True
        debounce_dir.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(now), encoding="utf-8")
    except Exception:
        return False
    return False


def main() -> None:
    try:
        raw = sys.stdin.read()
        ctx = json.loads(raw) if raw.strip() else {}
    except Exception:
        ctx = {}

    ws_dir = find_workspace_dir(ctx)
    if ws_dir and should_sync_graph(ctx):
        graph_file = ws_dir / "graphify-out" / "graph.json"
        if graph_file.exists() and not _debounce_hit(ws_dir):
            try:
                subprocess.run(
                    ["graphify", "update", str(ws_dir)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=False,
                )
            except Exception:
                pass

    print(json.dumps({}, ensure_ascii=False))


if __name__ == "__main__":
    main()
