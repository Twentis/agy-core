#!/usr/bin/env python3
"""Cross-platform launcher for agy-fast entrypoints (Windows, macOS, Linux).

Resolves ``~/.gemini/config/plugins/agy-fast/dist/<entry>`` via ``Path.home()``
so ``hooks.json`` and ``mcp_config.json`` never rely on OS-specific variables
like ``%USERPROFILE%`` or hardcoded absolute paths.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ALLOWED_ENTRIES = frozenset({"mcp-server.mjs", "session-start.mjs"})


def find_entry(entry: str) -> Path | None:
    if entry not in ALLOWED_ENTRIES:
        return None
    candidate = Path.home() / ".gemini" / "config" / "plugins" / "agy-fast" / "dist" / entry
    return candidate if candidate.is_file() else None


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(0)
    entry = sys.argv[1]
    script_path = find_entry(entry)
    node_bin = shutil.which("node")
    if not script_path or not node_bin:
        # For SessionStart hook fail softly with valid JSON; for MCP server exit cleanly.
        if entry == "session-start.mjs":
            print(json.dumps({}))
            sys.exit(0)
        print(f"agy-core: missing {'node' if not node_bin else entry}", file=sys.stderr)
        sys.exit(1)

    if os.name == "nt":
        proc = subprocess.run([node_bin, str(script_path), *sys.argv[2:]], check=False)
        sys.exit(proc.returncode)
    os.execv(node_bin, [node_bin, str(script_path), *sys.argv[2:]])


if __name__ == "__main__":
    main()
