#!/usr/bin/env python3
"""PreToolUse guard for agy-core: enforces Strict Orchestrator mode on Carbon & Claude.

When the main session (NOT a subagent) runs on standalone ``Gemini Carbon`` or
``Claude`` (Opus / Sonnet), direct hands-on tool calls are denied with a clear
delegation prompt so heavy/weekly quota is never burned on routine work.

Toggle in ``~/.gemini/cache/agy-core/config.json``:
    ``{"strictOrchestratorGuard": false}``
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CONFIG_PATH = Path.home() / ".gemini" / "cache" / "agy-core" / "config.json"
MODEL_SELECTION_RE = re.compile(
    r"Model Selection`\s+from\s+.+?\s+to\s+([^\r\n]+?)(?:\.\s+No need|\.\s*$|\r|\n|$)",
    re.IGNORECASE,
)

GUARDED_TOOLS = frozenset(
    {
        "read_file",
        "edit_file",
        "write_file",
        "run_command",
    }
)
GUARDED_SUFFIXES = ("apply_edits", "batch_search", "run_checks")


def is_guard_enabled(config_path: Path = CONFIG_PATH) -> bool:
    try:
        if config_path.exists():
            data = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return bool(data.get("strictOrchestratorGuard", True))
    except Exception:
        pass
    return True


def is_guarded_tool(tool_name: str) -> bool:
    name = (tool_name or "").strip()
    return name in GUARDED_TOOLS or any(name.endswith(sfx) for sfx in GUARDED_SUFFIXES)


def _read_steps(path_str: str) -> list[dict]:
    if not path_str:
        return []
    path = Path(path_str)
    if not path.exists():
        return []
    steps: list[dict] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    steps.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except Exception:
        return []
    return steps


def _is_subagent(steps: list[dict]) -> bool:
    if not steps:
        return False
    return not any(
        s.get("source") == "USER_EXPLICIT" or s.get("type") == "USER_INPUT"
        for s in steps
    )


def _resolve_model(data: dict, steps: list[dict]) -> str:
    raw = str(data.get("modelName") or "").strip()
    if raw and raw.lower() not in ("auto", "default", "none"):
        return raw
    for step in reversed(steps):
        if step.get("source") == "USER_EXPLICIT" or step.get("type") == "USER_INPUT":
            matches = list(MODEL_SELECTION_RE.finditer(str(step.get("content") or "")))
            if matches:
                return matches[-1].group(1).strip()
    return ""


def is_strict_orchestrator_model(model_str: str) -> bool:
    m = (model_str or "").strip().lower()
    if not m or "orchestrator" in m:
        return False
    return "carbon" in m or "claude" in m


def decide(data: dict, config_path: Path = CONFIG_PATH) -> dict:
    if not is_guard_enabled(config_path):
        return {"decision": "allow"}
    tool_name = str(data.get("toolName") or data.get("tool_name") or "").strip()
    if not is_guarded_tool(tool_name):
        return {"decision": "allow"}
    steps = _read_steps(str(data.get("transcriptPath") or ""))
    if _is_subagent(steps):
        return {"decision": "allow"}
    model = _resolve_model(data, steps)
    if not is_strict_orchestrator_model(model):
        return {"decision": "allow"}
    return {
        "decision": "deny",
        "reason": (
            f"[ORCHESTRATOR GUARD]: `{tool_name}` is blocked on `{model}` (Strict Orchestrator mode). "
            "Delegate hands-on reads, searches, edits, and commands to a subagent via "
            "`invoke_subagent`, `swarm`, or `agy --model gemini-helium-low/medium/high` "
            "(alternate: `gemini-4-hydrogen-*`). "
            "To disable: set `\"strictOrchestratorGuard\": false` in `~/.gemini/cache/agy-core/config.json`."
        ),
    }


def main() -> None:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        print(json.dumps({"decision": "allow"}))
        return
    print(json.dumps(decide(data), ensure_ascii=False))


if __name__ == "__main__":
    main()
