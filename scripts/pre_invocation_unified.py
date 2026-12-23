#!/usr/bin/env python3
"""Unified PreInvocation Hook for agy-core.

Combines three lightweight, turn-deduplicated signals in a single hook call:
1. Role-aware discipline guard (0 tokens for Neon / Hydrogen Low-Med-High / Orchestrator (*)).
2. Graphify autopilot reminder (main session only, when workspace has graph or >=2 code files).
3. Zero-token 24h update trigger (injects notice ONLY when a newer version is available).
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

# Ensure sibling imports work regardless of CWD
_SCRIPT_DIR = Path(__file__).resolve().parent
_AUTHOR_DIR = _SCRIPT_DIR.parent / "author"
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
if _AUTHOR_DIR.is_dir() and str(_AUTHOR_DIR) not in sys.path:
    sys.path.insert(0, str(_AUTHOR_DIR))

try:
    import check_env_updates  # type: ignore[import-not-found]  # noqa: E402
except ImportError:
    check_env_updates = None  # type: ignore[assignment]
import check_updates  # noqa: E402
import orchestration_feedback  # noqa: E402

DISCIPLINE_PREFIX = "[DISCIPLINE"
SUBAGENT_MARKER = "[SUBAGENT / WORKER CONTRACT]"
GRAPHIFY_MARKER = "[GRAPHIFY AUTOPILOT]"
UPDATE_MARKER = check_updates.UPDATE_MARKER
ENV_UPDATE_MARKER = getattr(check_env_updates, "ENV_UPDATE_MARKER", "[ENV/MODELS UPDATE - DELEGATE TO SUBAGENT]")
LEARNED_MARKER = orchestration_feedback.LEARNED_MARKER
SECOND_OPINION_MARKER = "[SECOND OPINION]"
ORCH_BLOCK_MARKER = "[ORCHESTRATOR BLOCKED]"
EXIT_CODE_RE = re.compile(r"Command exited with code (-?\d+)\.")

CODE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java",
    ".c", ".cpp", ".h", ".hpp", ".cs", ".php", ".rb", ".swift",
    ".kt", ".scala", ".lua", ".sh", ".ps1", ".sql",
}

MODEL_SELECTION_RE = re.compile(
    r"Model Selection`\s+from\s+.+?\s+to\s+([^\r\n]+?)(?:\.\s+No need|\.\s*$|\r|\n|$)",
    re.IGNORECASE,
)

LIGHTWEIGHT_GUARD_REMINDER = f"""{DISCIPLINE_PREFIX} - FLASH GUARD]:
1. VERIFY FIRST: Inspect paths & code before editing; never guess.
2. RED -> GREEN: Reproduce test failure before code edits; no stubs (`TODO`, `pass`, `except: pass`).
3. PROVE COMPLETION: Claim "done" only after exit code 0 test run; otherwise provide line-anchored `BLOCKED: <reason>`.
4. PEER ESCALATION: If stuck after 2 attempts, consult another model family via `agy models` / `swarm`."""

FLASH_ORCHESTRATOR_REMINDER = f"""{DISCIPLINE_PREFIX} - FLASH ORCHESTRATOR]:
1. ROUTING-11 (AUTO-DELEGATE >1 TASK): Count tasks before your first tool call (1 file/search/cmd = 1 task). If >1 task, NEVER run sequentially — immediately fan out to subagents (`Flash Low` for fast lookup/logs; `Hydrogen Low/Medium/High/XHigh` via `swarm`/`agy --model` for coding/harder work).
2. RED -> GREEN: Reproduce failures before edits; no stubs (`TODO`, `pass`, `except: pass`).
3. PROVE COMPLETION: Claim "done" only after exit code 0 test run; otherwise line-anchored `BLOCKED: <reason>`.
4. PEERS: If stuck after 2 attempts, escalate to another model family via `agy models` / `swarm`."""

HYDROGEN_ORCHESTRATOR_REMINDER = (
    f"{DISCIPLINE_PREFIX} - ORCHESTRATOR]: "
    "ROUTING-11 applies: count tasks before your first tool call (1 file/search/cmd = 1 task). "
    "If >1 task, fan out to subagents in parallel (prefer `gemini-helium-{low,medium,high}` for efficiency/fewer repeat reads; "
    "`gemini-4-hydrogen-*` as alternate executor). Choose model & effort based on task complexity. "
    "Consult a cross-family peer (Second Opinion) after 2 failed attempts or on architecture forks. Verify with exit code 0."
)

HEAVY_DELEGATION_REMINDER = (
    f"{DISCIPLINE_PREFIX} - DELEGATE ROUTINE]: "
    "ROUTING-11 STRICT ORCHESTRATOR (Carbon/Claude on ANY effort): do NOT call "
    "`read_file`, `batch_search`, `edit_file`, `write_file`, `apply_edits`, `run_command`, or `run_checks` yourself — "
    "even for 1 task. Delegate ALL hands-on work to subagents (`invoke_subagent` / `swarm` / `agy --model`): "
    "prefer `gemini-helium-{low,medium,high}` (40% fewer output tokens, 54% fewer repeat reads) or `gemini-4-hydrogen-*` "
    "as alternate. Request a cross-family Second Opinion after 2 failed fixes or architecture forks. "
    "Act strictly as Architect, Strategist, Reviewer, and Synthesizer."
)

SUBAGENT_REMINDER = (
    f"{SUBAGENT_MARKER}: Execute directly (RED -> GREEN, run verification commands), "
    "avoid redundant subagents, filter raw logs, and return concise outcome: status, diff, test output."
)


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


def _is_subagent_session(steps: list[dict]) -> bool:
    if not steps:
        return False
    return not any(
        s.get("source") == "USER_EXPLICIT" or s.get("type") == "USER_INPUT"
        for s in steps
    )


def _turn_injected_text(steps: list[dict]) -> str:
    turn_start = 0
    for i, step in enumerate(steps):
        if step.get("source") == "USER_EXPLICIT" or step.get("type") == "USER_INPUT":
            turn_start = i
    chunks: list[str] = []
    for step in steps[turn_start:]:
        if step.get("type") in ("SYSTEM_MESSAGE", "EPHEMERAL_MESSAGE"):
            chunks.append(str(step.get("content", "")))
    return "\n".join(chunks)


def _extract_latest_model_from_text(text: str) -> str:
    matches = list(MODEL_SELECTION_RE.finditer(text or ""))
    return matches[-1].group(1).strip() if matches else ""


def _resolve_active_model(data: dict, steps: list[dict]) -> str:
    raw_model = str(data.get("modelName") or "").strip()
    if raw_model and raw_model.lower() not in ("auto", "default", "none"):
        return raw_model

    from_last_input = _extract_latest_model_from_text(str(data.get("lastUserInput") or ""))
    if from_last_input:
        return from_last_input

    for step in reversed(steps):
        if step.get("source") == "USER_EXPLICIT" or step.get("type") == "USER_INPUT":
            found = _extract_latest_model_from_text(str(step.get("content") or ""))
            if found:
                return found
    return ""


def _select_guard_text(model_str: str) -> str | None:
    m = (model_str or "").strip().lower()
    if not m or "orchestrator" in m:
        return None
    if "claude" in m or "carbon" in m or "argon" in m:
        return HEAVY_DELEGATION_REMINDER
    if ("hydrogen" in m or "helium" in m) and ("xhigh" in m or "extra" in m):
        return HYDROGEN_ORCHESTRATOR_REMINDER
    if "flash" in m:
        if "high" in m:
            return FLASH_ORCHESTRATOR_REMINDER
        return LIGHTWEIGHT_GUARD_REMINDER
    return None


def _find_workspace_dirs(ctx: dict) -> list[Path]:
    dirs: list[Path] = []
    seen: set[str] = set()
    for p in ctx.get("workspacePaths") or []:
        if p:
            candidate = Path(p)
            if candidate.is_dir():
                key = str(candidate.resolve()).lower()
                if key not in seen:
                    seen.add(key)
                    dirs.append(candidate)
    if not dirs:
        cwd = Path.cwd()
        if cwd.is_dir():
            dirs.append(cwd)
    return dirs


def _find_workspace_dir(ctx: dict) -> Path | None:
    dirs = _find_workspace_dirs(ctx)
    return dirs[0] if dirs else None


def _count_trailing_verify_failures(steps: list[dict]) -> int:
    """Count consecutive failed tool results in the current turn (exit code != 0)."""
    turn_start = 0
    for i, step in enumerate(steps):
        if step.get("source") == "USER_EXPLICIT" or step.get("type") == "USER_INPUT":
            turn_start = i
    outcomes: list[int] = []
    for step in steps[turn_start:]:
        if step.get("type") != "GENERIC":
            continue
        content = str(step.get("content", ""))
        m = EXIT_CODE_RE.search(content)
        if m:
            outcomes.append(int(m.group(1)))
        elif "Verify: FAIL" in content:
            outcomes.append(1)
        elif "Verify: PASS" in content:
            outcomes.append(0)
    streak = 0
    for code in reversed(outcomes):
        if code != 0:
            streak += 1
        else:
            break
    return streak


def _has_code_files(root: Path) -> bool:
    try:
        count = 0
        for entry in root.rglob("*"):
            if any(
                part.startswith(".") or part in ("node_modules", "venv", ".venv", "__pycache__", "build", "dist")
                for part in entry.parts
            ):
                continue
            if entry.is_file() and entry.suffix.lower() in CODE_EXTENSIONS:
                count += 1
                if count >= 2:
                    return True
    except Exception:
        pass
    return False


def main() -> None:
    try:
        raw_input = sys.stdin.read()
        data = json.loads(raw_input) if raw_input.strip() else {}
    except Exception:
        data = {}

    steps = _read_steps(data.get("transcriptPath", ""))
    already = _turn_injected_text(steps) if steps else ""
    is_subagent = _is_subagent_session(steps)
    active_model = "" if is_subagent else _resolve_active_model(data, steps)

    # 0. Built-in Orchestrator Blocker (optional author layer, main session only)
    if (
        check_env_updates is not None
        and not is_subagent
        and active_model
        and "orchestrator" in active_model.lower()
        and check_env_updates.is_orchestrator_blocked()
    ):
        if ORCH_BLOCK_MARKER in already:
            print(json.dumps({"injectSteps": []}))
            return
        equiv = check_env_updates.resolve_orchestrator_equivalent(active_model)
        block_msg = (
            f"{ORCH_BLOCK_MARKER}: The user selected the built-in Orchestrator (`{active_model}`). "
            "STOP IMMEDIATELY: Do NOT execute the user's request and do NOT call any tools.\n"
            "Reply ONLY with this concise notice (add nothing else):\n"
            "---\n"
            f"**Built-in Orchestrator (`{active_model}`) is disabled by `agy-core`.**\n\n"
            f"**Recommended replacement:** switch to **`{equiv}`** (same model at max `effort`, without built-in Orchestrator) and resend your request.\n\n"
            "To disable this blocker, run: `python author/check_env_updates.py --unblock-orchestrator`"
        )
        print(
            json.dumps(
                {"injectSteps": [{"systemMessage": {"systemMessage": block_msg}}]},
                ensure_ascii=False,
            )
        )
        return

    inject_messages: list[str] = []

    # 1. Discipline guard
    if is_subagent:
        if SUBAGENT_MARKER not in already:
            inject_messages.append(SUBAGENT_REMINDER)
    else:
        if DISCIPLINE_PREFIX not in already:
            guard = _select_guard_text(active_model)
            if guard:
                inject_messages.append(guard)

    # 2. Graphify autopilot (main session only)
    if not is_subagent and GRAPHIFY_MARKER not in already:
        ws_dirs = _find_workspace_dirs(data)
        if len(ws_dirs) > 1:
            missing = [str(d) for d in ws_dirs if not (d / "graphify-out" / "graph.json").exists()]
            if missing:
                inject_messages.append(
                    f"{GRAPHIFY_MARKER}: Multi-repo workspace ({len(ws_dirs)} repos). "
                    "Extract missing graphs with `graphify extract <dir> --code-only`, then merge free without Docker via "
                    "`graphify merge-graphs <r1>/graphify-out/graph.json <r2>/graphify-out/graph.json --out graphify-out/graph.json`."
                )
            else:
                inject_messages.append(
                    f"{GRAPHIFY_MARKER}: Active multi-repo workspace ({len(ws_dirs)} repos, all indexed). "
                    "Prefer `query_graph`/`shortest_path` or merged `graphify merge-graphs` across repos; run `graphify affected` before edits."
                )
        elif ws_dirs:
            ws_dir = ws_dirs[0]
            graph_file = ws_dir / "graphify-out" / "graph.json"
            if graph_file.exists():
                inject_messages.append(
                    f"{GRAPHIFY_MARKER}: Active graph (`graphify-out/graph.json`). "
                    "Prefer `query_graph`/`shortest_path` over blind grep; run `graphify affected` before non-trivial edits."
                )
            elif _has_code_files(ws_dir):
                inject_messages.append(
                    f"{GRAPHIFY_MARKER}: Code workspace without graph. "
                    "Run `graphify extract . --code-only` first (1-2s AST, 0 LLM tokens), then use `query_graph`."
                )

    # 3. Zero-token 24h package update trigger (main session only, silent when up to date)
    if not is_subagent and UPDATE_MARKER not in already:
        try:
            update_notice = check_updates.get_update_notice()
            if update_notice:
                inject_messages.append(update_notice)
        except Exception:
            pass

    # 4. Zero-token 24h Antigravity harness & models update trigger (optional author layer)
    if check_env_updates is not None and not is_subagent and ENV_UPDATE_MARKER not in already:
        try:
            env_notice = check_env_updates.get_env_update_notice()
            if env_notice:
                inject_messages.append(env_notice)
        except Exception:
            pass

    # 5. Self-updating orchestration notes (0 tokens when empty)
    if not is_subagent and LEARNED_MARKER not in already:
        try:
            learned_hint = orchestration_feedback.get_learned_hint()
            if learned_hint:
                inject_messages.append(learned_hint)
        except Exception:
            pass

    # 6. Auto-hint for cross-family Second Opinion after 2 consecutive failures
    if not is_subagent and SECOND_OPINION_MARKER not in already:
        if _count_trailing_verify_failures(steps) >= 2:
            inject_messages.append(
                f"{SECOND_OPINION_MARKER}: 2+ consecutive verification failures detected in this turn. "
                "Consider consulting a different model family via `agy --model <other-family> -p \"<compact fact-pack>\"` "
                "or `swarm` before trying another patch."
            )

    if not inject_messages:
        print(json.dumps({"injectSteps": []}))
        return

    combined = "\n\n".join(inject_messages)
    output = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": combined,
                }
            }
        ]
    }
    print(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()
