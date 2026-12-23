#!/usr/bin/env python3
"""Unified Stop-hook verification gate for agy-core.

Ensures code or structured config edits (via ``edit_file``, ``write_file``, or
``agy-fast`` ``apply_edits``) are followed by a real passing verification
(via ``run_command``, ``agy-fast`` ``run_checks``, inline ``apply_edits.verify``,
or a completed subagent), OR by an explicit line-anchored ``BLOCKED:`` /
``not verified:`` disclaimer.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MAX_BLOCKED_ATTEMPTS = 2

INTERNAL_PATH_MARKERS = (
    "antigravity/brain",
    "transcript.jsonl",
    "scratch/claude_",
    ".system_generated/",
)

DOC_ONLY_EXTENSIONS = frozenset(
    {
        ".md",
        ".txt",
        ".rst",
        ".adoc",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".svg",
        ".ico",
        ".pdf",
        ".csv",
        ".gitignore",
        ".gitattributes",
        ".editorconfig",
    }
)

DOC_ONLY_FILENAMES = frozenset({"license", "license.txt", "license.md", "notice"})

DENYLIST_HEADS = frozenset(
    {
        "dir", "ls", "get-childitem", "gci", "cat", "type", "get-content", "gc",
        "select-string", "sls", "rg", "grep", "find", "where", "where.exe",
        "get-command", "gcm", "test-path", "resolve-path", "get-item",
        "remove-item", "rm", "del", "mkdir", "new-item", "cp", "copy-item",
        "mv", "move-item", "echo", "write-host", "write-output", "clear-host",
        "cls", "pwd", "get-location", "start-sleep", "sleep", "graphify",
    }
)

DENYLIST_GIT_SUBCOMMANDS = frozenset(
    {"status", "diff", "log", "show", "branch", "add", "fetch", "stash"}
)

ESCAPE_LINE_RE = re.compile(
    r"^\s*(?:[-*•>]\s*)?(?:blocked|not\s+verified)\s*:\s*\S+",
    re.IGNORECASE | re.MULTILINE,
)
EXIT_CODE_RE = re.compile(r"Command exited with code (-?\d+)\.")
VERIFY_FAIL_RE = re.compile(
    r"(?:\bFAIL\b|\bFAILED\b|exit(?:\s+code)?\s*[:=]?\s*[1-9]\d*|errors?:\s*[1-9]\d*|Verify:\s*FAIL)",
    re.IGNORECASE,
)
VERIFY_PASS_RE = re.compile(
    r"(?:\bPASS\b|\bPASSED\b|all\s+\d+\s+checks?\s+passed|exit(?:\s+code)?\s*[:=]?\s*0\b|Verify:\s*OK|Verify:\s*PASS)",
    re.IGNORECASE,
)
BG_TASK_RE = re.compile(r"task id:\s*([A-Za-z0-9_./-]+)")
SENDER_RE = re.compile(r"sender=([A-Za-z0-9_./-]+)")


def allow_response() -> None:
    print(json.dumps({"decision": "allow"}))
    sys.exit(0)


def block_response(reason: str) -> None:
    print(json.dumps({"decision": "continue", "reason": reason}, ensure_ascii=False))
    sys.exit(0)


def _strip_quotes(raw: str) -> str:
    val = str(raw).strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        try:
            decoded = json.loads(val)
            if isinstance(decoded, str):
                return decoded.strip()
        except Exception:
            pass
        return val[1:-1].strip()
    return val


def is_internal_path(path_str: str) -> bool:
    norm = _strip_quotes(path_str).replace("\\", "/").lower()
    if not norm:
        return False
    return any(marker in norm for marker in INTERNAL_PATH_MARKERS)


def is_doc_only_path(path_str: str) -> bool:
    clean = _strip_quotes(path_str)
    if not clean:
        return False
    p = Path(clean)
    name_lower = p.name.lower()
    if name_lower in DOC_ONLY_FILENAMES or name_lower in DOC_ONLY_EXTENSIONS:
        return True
    return p.suffix.lower() in DOC_ONLY_EXTENSIONS


def is_tracked_code_edit(path_str: str) -> bool:
    return bool(path_str) and not is_internal_path(path_str) and not is_doc_only_path(path_str)


def _is_apply_edits_tool(name: str) -> bool:
    return name.endswith("apply_edits")


def _is_run_checks_tool(name: str) -> bool:
    return name.endswith("run_checks")


def _extract_apply_edits_paths(args: dict) -> list[str]:
    raw_edits = args.get("edits")
    if isinstance(raw_edits, str):
        try:
            raw_edits = json.loads(raw_edits)
        except Exception:
            return []
    if not isinstance(raw_edits, list):
        return []
    paths: list[str] = []
    for entry in raw_edits:
        if isinstance(entry, dict) and entry.get("path"):
            paths.append(str(entry["path"]))
    return paths


def _split_unquoted_clauses(command_line: str) -> list[str]:
    clauses: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(command_line)
    while i < n:
        ch = command_line[i]
        if ch == "\\" and quote == '"' and i + 1 < n:
            buf.append(ch)
            buf.append(command_line[i + 1])
            i += 2
            continue
        if ch in ('"', "'"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
            buf.append(ch)
            i += 1
            continue
        if quote is None:
            if command_line[i : i + 2] in ("&&", "||"):
                clauses.append("".join(buf).strip())
                buf.clear()
                i += 2
                continue
            if ch in (";", "|", "\n", "\r"):
                clauses.append("".join(buf).strip())
                buf.clear()
                i += 1
                continue
        buf.append(ch)
        i += 1
    if buf:
        clauses.append("".join(buf).strip())
    return [c for c in clauses if c]


def _strip_clause_wrappers(clause: str) -> str:
    tokens = clause.strip().split()
    while tokens:
        head = tokens[0].lower()
        if head == "&" and len(tokens) > 1:
            tokens = tokens[1:]
            continue
        if head in ("cd", "set-location", "sl", "push-location", "pushd") and len(tokens) >= 2:
            tokens = tokens[2:]
            continue
        if re.match(r"^\$env:[A-Za-z_][A-Za-z0-9_]*=.*", tokens[0], re.IGNORECASE):
            tokens = tokens[1:]
            continue
        break
    return " ".join(tokens)


def _is_verification_clause(clause: str) -> bool:
    stripped = _strip_clause_wrappers(clause)
    if not stripped:
        return False
    tokens = stripped.split()
    head = Path(tokens[0].strip("\"'")).name.lower()
    if head in DENYLIST_HEADS:
        return False
    if head == "git":
        sub = tokens[1].lower() if len(tokens) > 1 else ""
        if not sub or sub in DENYLIST_GIT_SUBCOMMANDS:
            return False
    lower_tokens = [t.lower() for t in tokens[1:]]
    if any(flag in ("--version", "-h", "--help", "--collect-only") for flag in lower_tokens):
        return False
    return True


def is_verification_command(command_line: str) -> bool:
    clean = _strip_quotes(command_line)
    if not clean:
        return False
    return any(_is_verification_clause(clause) for clause in _split_unquoted_clauses(clean))


def read_transcript_steps(path: Path) -> list[dict]:
    steps: list[dict] = []
    if not path.exists():
        return steps
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                steps.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return steps


def find_turn_start_idx(steps: list[dict]) -> int:
    last_user_idx = 0
    for i, step in enumerate(steps):
        if step.get("source") == "USER_EXPLICIT" or step.get("type") == "USER_INPUT":
            last_user_idx = i
    return last_user_idx


def get_tool_result_step(steps: list[dict], planner_pos: int, tool_idx: int) -> dict | None:
    generic_steps: list[dict] = []
    for idx in range(planner_pos + 1, len(steps)):
        if steps[idx].get("type") == "PLANNER_RESPONSE":
            break
        if steps[idx].get("type") == "GENERIC":
            generic_steps.append(steps[idx])
    if 0 <= tool_idx < len(generic_steps):
        return generic_steps[tool_idx]
    return None


def resolve_command_outcome(
    steps: list[dict],
    planner_pos: int,
    tool_idx: int,
    bg_outcomes: dict[str, tuple[int, str]],
) -> tuple[int | None, str]:
    res_step = get_tool_result_step(steps, planner_pos, tool_idx)
    if res_step is None:
        return None, ""
    content = str(res_step.get("content", ""))
    match = EXIT_CODE_RE.search(content)
    if match:
        return int(match.group(1)), str(res_step.get("created_at", ""))
    bg_match = BG_TASK_RE.search(content)
    if bg_match:
        task_id = bg_match.group(1)
        if task_id in bg_outcomes:
            return bg_outcomes[task_id]
    return None, ""


def resolve_mcp_verify_outcome(steps: list[dict], planner_pos: int, tool_idx: int) -> int | None:
    """Infer pass (0) / fail (1) from agy-fast run_checks or apply_edits(verify) output."""
    res_step = get_tool_result_step(steps, planner_pos, tool_idx)
    if res_step is None:
        return None
    content = str(res_step.get("content", ""))
    if not content.strip():
        return None
    code_m = EXIT_CODE_RE.search(content)
    if code_m:
        return int(code_m.group(1))
    if VERIFY_FAIL_RE.search(content):
        return 1
    if VERIFY_PASS_RE.search(content):
        return 0
    return None


def _collect_system_outcomes(steps: list[dict], start_idx: int) -> tuple[dict[str, tuple[int, str]], dict[str, str]]:
    bg_outcomes: dict[str, tuple[int, str]] = {}
    subagent_completions: dict[str, str] = {}
    for step in steps[start_idx:]:
        if step.get("type") != "SYSTEM_MESSAGE":
            continue
        content = str(step.get("content", ""))
        ts = str(step.get("created_at", ""))
        sender_m = SENDER_RE.search(content)
        if not sender_m:
            continue
        sender = sender_m.group(1)
        subagent_completions[sender] = ts
        code_m = EXIT_CODE_RE.search(content)
        if code_m:
            bg_outcomes[sender] = (int(code_m.group(1)), ts)
    return bg_outcomes, subagent_completions


def _extract_subagent_info(result_step: dict | None) -> tuple[str, str]:
    if not result_step:
        return "", ""
    content = str(result_step.get("content", ""))
    conv_id = ""
    log_uri = ""
    conv_m = re.search(r'"conversationId"\s*:\s*"([^"]+)"', content)
    if conv_m:
        conv_id = conv_m.group(1)
    uri_m = re.search(r'"logAbsoluteUri"\s*:\s*"([^"]+)"', content)
    if uri_m:
        log_uri = uri_m.group(1)
    return conv_id, log_uri


def _resolve_subagent_transcript_path(parent_path: Path, conv_id: str, log_uri: str) -> Path | None:
    if log_uri:
        try:
            parsed = urlparse(log_uri)
            if parsed.scheme == "file":
                candidate = Path(url2pathname(unquote(parsed.path)))
                if candidate.exists():
                    return candidate
        except Exception:
            pass
    if conv_id and len(parent_path.parents) >= 3:
        fallback = parent_path.parents[2] / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
        if fallback.exists():
            return fallback
    return None


def verify_subagent_transcript(sub_path: Path, min_ts: str) -> bool:
    steps = read_transcript_steps(sub_path)
    if not steps:
        return False
    bg_outcomes, _ = _collect_system_outcomes(steps, 0)
    last_edit_pos = (-1, -1)
    last_pass_pos = (-1, -1)

    for pos, step in enumerate(steps):
        if step.get("type") != "PLANNER_RESPONSE":
            continue
        step_ts = str(step.get("created_at", ""))
        for tool_idx, tc in enumerate(step.get("tool_calls") or []):
            name = tc.get("name", "")
            args = tc.get("args") or {}
            cur_pos = (pos, tool_idx)
            if name in ("write_file", "edit_file"):
                if is_tracked_code_edit(args.get("Path", "")):
                    last_edit_pos = cur_pos
            elif _is_apply_edits_tool(name):
                if any(is_tracked_code_edit(p) for p in _extract_apply_edits_paths(args)):
                    last_edit_pos = cur_pos
                if args.get("verify"):
                    code = resolve_mcp_verify_outcome(steps, pos, tool_idx)
                    if code == 0 and (not min_ts or not step_ts or step_ts >= min_ts):
                        last_pass_pos = cur_pos
            elif name == "run_command":
                if not is_verification_command(args.get("CommandLine", "")):
                    continue
                code, done_ts = resolve_command_outcome(steps, pos, tool_idx, bg_outcomes)
                effective_ts = done_ts or step_ts
                if code == 0 and (not min_ts or not effective_ts or effective_ts >= min_ts):
                    last_pass_pos = cur_pos
            elif _is_run_checks_tool(name):
                code = resolve_mcp_verify_outcome(steps, pos, tool_idx)
                if code == 0 and (not min_ts or not step_ts or step_ts >= min_ts):
                    last_pass_pos = cur_pos

    return last_pass_pos != (-1, -1) and last_pass_pos > last_edit_pos


def has_line_anchored_escape(text: str) -> bool:
    return bool(text and ESCAPE_LINE_RE.search(text))


def _record_delegation_telemetry(
    subagent_models: list[str],
    passed: bool,
) -> None:
    """Best-effort auto-logging of subagent/swarm usage into orchestration_feedback."""
    if not subagent_models:
        return
    try:
        script_dir = Path(__file__).resolve().parent
        if str(script_dir) not in sys.path:
            sys.path.insert(0, str(script_dir))
        import orchestration_feedback  # noqa: E402

        outcome = "ok" if passed else "fail"
        seen: set[str] = set()
        for model in subagent_models:
            norm = (model or "subagent").strip()
            if norm in seen:
                continue
            seen.add(norm)
            orchestration_feedback.log_observation(
                task_type="delegation",
                model=norm,
                outcome=outcome,
                note="",
            )
    except Exception:
        pass


def main() -> None:
    try:
        raw_input = sys.stdin.read()
        data = json.loads(raw_input) if raw_input.strip() else {}
    except Exception:
        allow_response()

    if data.get("executionNum", 0) >= MAX_BLOCKED_ATTEMPTS:
        allow_response()
    if data.get("terminationReason") != "NO_TOOL_CALL":
        allow_response()

    transcript_path_str = data.get("transcriptPath", "")
    if not transcript_path_str:
        allow_response()

    transcript_path = Path(transcript_path_str)
    try:
        steps = read_transcript_steps(transcript_path)
    except Exception:
        allow_response()
    if not steps:
        allow_response()

    turn_start = find_turn_start_idx(steps)
    bg_outcomes, subagent_completions = _collect_system_outcomes(steps, turn_start)

    last_code_edit_pos = (-1, -1)
    last_code_edit_ts = ""
    last_verif_cmd_pos = (-1, -1)
    last_verif_cmd_code: int | None = None
    subagent_calls: list[tuple[tuple[int, int], str, str]] = []
    delegated_models: list[str] = []
    last_model_response = ""

    for pos in range(turn_start, len(steps)):
        step = steps[pos]
        if step.get("type") != "PLANNER_RESPONSE":
            continue
        content = step.get("content")
        if content:
            last_model_response = str(content)
        step_ts = str(step.get("created_at", ""))

        for tool_idx, tc in enumerate(step.get("tool_calls") or []):
            name = tc.get("name", "")
            args = tc.get("args") or {}
            cur_pos = (pos, tool_idx)

            if name in ("write_file", "edit_file"):
                if is_tracked_code_edit(args.get("Path", "")):
                    last_code_edit_pos = cur_pos
                    last_code_edit_ts = step_ts
            elif _is_apply_edits_tool(name):
                if any(is_tracked_code_edit(p) for p in _extract_apply_edits_paths(args)):
                    last_code_edit_pos = cur_pos
                    last_code_edit_ts = step_ts
                if args.get("verify"):
                    code = resolve_mcp_verify_outcome(steps, pos, tool_idx)
                    if code is not None:
                        last_verif_cmd_pos = cur_pos
                        last_verif_cmd_code = code
            elif name == "run_command":
                if not is_verification_command(args.get("CommandLine", "")):
                    continue
                code, _ = resolve_command_outcome(steps, pos, tool_idx, bg_outcomes)
                if code is not None:
                    last_verif_cmd_pos = cur_pos
                    last_verif_cmd_code = code
            elif _is_run_checks_tool(name):
                code = resolve_mcp_verify_outcome(steps, pos, tool_idx)
                if code is not None:
                    last_verif_cmd_pos = cur_pos
                    last_verif_cmd_code = code
            elif name == "invoke_subagent":
                delegated_models.append(str(args.get("Model") or "inherit"))
                conv_id, log_uri = _extract_subagent_info(get_tool_result_step(steps, pos, tool_idx))
                if conv_id:
                    subagent_calls.append((cur_pos, conv_id, log_uri))
            elif name == "swarm" and str(args.get("action") or "") == "add":
                delegated_models.append(str(args.get("model") or "inherit"))

    if last_code_edit_pos == (-1, -1):
        allow_response()
    if has_line_anchored_escape(last_model_response):
        allow_response()

    if last_verif_cmd_pos >= last_code_edit_pos and last_verif_cmd_pos != (-1, -1):
        if last_verif_cmd_code == 0:
            _record_delegation_telemetry(delegated_models, passed=True)
            allow_response()
        _record_delegation_telemetry(delegated_models, passed=False)
        block_response(
            "[STOP GATE]: The last verification command failed "
            f"(exit code {last_verif_cmd_code}). Fix the issue and re-run verification, or "
            "explicitly start a line with `BLOCKED: <reason>`."
        )

    for sub_pos, conv_id, log_uri in reversed(subagent_calls):
        if sub_pos <= last_code_edit_pos:
            break
        if conv_id not in subagent_completions:
            continue
        sub_path = _resolve_subagent_transcript_path(transcript_path, conv_id, log_uri)
        if sub_path and verify_subagent_transcript(sub_path, last_code_edit_ts):
            _record_delegation_telemetry(delegated_models, passed=True)
            allow_response()

    block_response(
        "[STOP GATE]: Code or config files were modified, but no valid verification command "
        "passed after the edit (locally or via a completed subagent).\n"
        "Rule 5: 'Done' requires a passing verification command whose output you inspected.\n"
        "Run verification (`run_command`, `run_checks`, or `apply_edits` with `verify`), or "
        "explicitly start a line with `BLOCKED: <reason>`."
    )


if __name__ == "__main__":
    main()
