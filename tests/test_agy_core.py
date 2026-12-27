from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PLUGIN_DIR / "scripts"
AUTHOR_DIR = PLUGIN_DIR / "author"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if AUTHOR_DIR.is_dir() and str(AUTHOR_DIR) not in sys.path:
    sys.path.insert(0, str(AUTHOR_DIR))

try:
    import check_env_updates  # type: ignore[import-not-found]  # noqa: E402
except ImportError:
    check_env_updates = None  # type: ignore[assignment]
import apply_updates  # noqa: E402
import check_updates  # noqa: E402
import doctor  # noqa: E402
import orchestration_feedback  # noqa: E402
import post_tool_hook  # noqa: E402
import pre_tool_guard  # noqa: E402
import run_agy_fast  # noqa: E402

STOP_SCRIPT = SCRIPTS_DIR / "verify_completion_gate.py"
PRE_SCRIPT = SCRIPTS_DIR / "pre_invocation_unified.py"
POST_SCRIPT = SCRIPTS_DIR / "post_tool_hook.py"


def _write_transcript(path: Path, steps: list[dict]) -> Path:
    lines = [json.dumps(step, ensure_ascii=False) for step in steps]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _run_hook(script: Path, payload: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(proc.stdout.strip() or "{}")


def _user_step(idx: int = 0, text: str = "Fix the bug", ts: str = "2026-12-23T00:00:00Z") -> dict:
    return {
        "step_index": idx,
        "source": "USER_EXPLICIT",
        "type": "USER_INPUT",
        "status": "DONE",
        "created_at": ts,
        "content": text,
    }


def _planner_step(
    idx: int,
    tool_calls: list[dict] | None = None,
    content: str = "",
    ts: str = "2026-12-23T00:00:05Z",
) -> dict:
    step = {
        "step_index": idx,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "created_at": ts,
        "content": content,
    }
    if tool_calls is not None:
        step["tool_calls"] = tool_calls
    return step


def _generic_step(idx: int, content: str, ts: str = "2026-12-23T00:00:06Z") -> dict:
    return {
        "step_index": idx,
        "source": "MODEL",
        "type": "GENERIC",
        "status": "DONE",
        "created_at": ts,
        "content": content,
    }


def _stop_payload(transcript: Path, execution_num: int = 0) -> dict:
    return {
        "executionNum": execution_num,
        "terminationReason": "NO_TOOL_CALL",
        "transcriptPath": str(transcript),
        "hookEventName": "Stop",
    }


# --- Stop Gate: built-in + agy-fast ---


def test_stop_blocks_apply_edits_code_without_verify(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "t1.jsonl",
        [
            _user_step(0),
            _planner_step(
                1,
                tool_calls=[
                    {
                        "name": "mcp_agy-core_fast_apply_edits",
                        "args": {"edits": [{"path": "src/app.py", "hunks": []}]},
                    }
                ],
            ),
            _generic_step(2, "Applied 1 edit to src/app.py"),
            _planner_step(3, content="Done!"),
        ],
    )
    assert _run_hook(STOP_SCRIPT, _stop_payload(transcript))["decision"] == "continue"


def test_stop_allows_apply_edits_doc_only(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "t2.jsonl",
        [
            _user_step(0),
            _planner_step(
                1,
                tool_calls=[
                    {
                        "name": "mcp_agy-core_fast_apply_edits",
                        "args": {"edits": [{"path": "README.md", "hunks": []}]},
                    }
                ],
            ),
            _generic_step(2, "Applied 1 edit to README.md"),
            _planner_step(3, content="Updated docs."),
        ],
    )
    assert _run_hook(STOP_SCRIPT, _stop_payload(transcript))["decision"] == "allow"


def test_stop_allows_apply_edits_with_passing_inline_verify(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "t3.jsonl",
        [
            _user_step(0),
            _planner_step(
                1,
                tool_calls=[
                    {
                        "name": "mcp_agy-core_fast_apply_edits",
                        "args": {
                            "edits": [{"path": "src/app.py", "hunks": []}],
                            "verify": "pytest -q",
                        },
                    }
                ],
            ),
            _generic_step(2, "Applied 1 edit.\nVerify: PASS (exit code 0)"),
            _planner_step(3, content="Done and verified."),
        ],
    )
    assert _run_hook(STOP_SCRIPT, _stop_payload(transcript))["decision"] == "allow"


def test_stop_blocks_apply_edits_with_failing_inline_verify(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "t4.jsonl",
        [
            _user_step(0),
            _planner_step(
                1,
                tool_calls=[
                    {
                        "name": "mcp_agy-core_fast_apply_edits",
                        "args": {
                            "edits": [{"path": "src/app.py", "hunks": []}],
                            "verify": "pytest -q",
                        },
                    }
                ],
            ),
            _generic_step(2, "Applied 1 edit.\nVerify: FAIL (exit code 1)"),
            _planner_step(3, content="Done."),
        ],
    )
    assert _run_hook(STOP_SCRIPT, _stop_payload(transcript))["decision"] == "continue"


def test_stop_allows_run_checks_pass_after_edit(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "t5.jsonl",
        [
            _user_step(0),
            _planner_step(1, tool_calls=[{"name": "edit_file", "args": {"Path": '"C:\\repo\\app.py"'}}]),
            _generic_step(2, "Edited app.py"),
            _planner_step(3, tool_calls=[{"name": "mcp_agy-core_fast_run_checks", "args": {"commands": []}}]),
            _generic_step(4, "All 2 checks passed (exit 0)."),
            _planner_step(5, content="Verified."),
        ],
    )
    assert _run_hook(STOP_SCRIPT, _stop_payload(transcript))["decision"] == "allow"


def test_stop_blocks_run_checks_fail_after_edit(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "t6.jsonl",
        [
            _user_step(0),
            _planner_step(1, tool_calls=[{"name": "edit_file", "args": {"Path": '"C:\\repo\\app.py"'}}]),
            _generic_step(2, "Edited app.py"),
            _planner_step(3, tool_calls=[{"name": "mcp_agy-core_fast_run_checks", "args": {"commands": []}}]),
            _generic_step(4, "Check unit-tests FAILED (exit code 1)."),
            _planner_step(5, content="Looks fine."),
        ],
    )
    assert _run_hook(STOP_SCRIPT, _stop_payload(transcript))["decision"] == "continue"


def test_stop_blocks_denylisted_command_only(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "t7.jsonl",
        [
            _user_step(0),
            _planner_step(1, tool_calls=[{"name": "edit_file", "args": {"Path": '"C:\\repo\\app.py"'}}]),
            _generic_step(2, "Edited app.py"),
            _planner_step(3, tool_calls=[{"name": "run_command", "args": {"CommandLine": '"git status"'}}]),
            _generic_step(4, "Command exited with code 0.\nClean"),
            _planner_step(5, content="Done."),
        ],
    )
    assert _run_hook(STOP_SCRIPT, _stop_payload(transcript))["decision"] == "continue"


# --- Update Checker (zero-token 24h TTL) ---


def test_update_checker_respects_24h_ttl_and_zero_tokens_when_current(tmp_path: Path) -> None:
    cache = tmp_path / "update_state.json"
    calls = 0

    def fake_fetch():
        nonlocal calls
        calls += 1
        return {"agy-fast": "0.4.0", "graphifyy": "0.9.109"}

    t0 = 1_700_000_000.0
    st1 = check_updates.check_and_cache(
        cache_path=cache,
        ttl_seconds=86400,
        now_ts=t0,
        installed_override={"agy-fast": "0.4.0", "graphifyy": "0.9.109"},
        latest_fetcher=fake_fetch,
    )
    assert calls == 1
    assert st1["updates"] == []
    assert check_updates.format_update_notice(st1["updates"]) is None

    # Within 24h TTL -> NO network call
    st2 = check_updates.check_and_cache(
        cache_path=cache,
        ttl_seconds=86400,
        now_ts=t0 + 3600,
        installed_override={"agy-fast": "0.4.0", "graphifyy": "0.9.109"},
        latest_fetcher=fake_fetch,
    )
    assert calls == 1
    assert st2["updates"] == []

    # After 24h TTL -> fetches again
    check_updates.check_and_cache(
        cache_path=cache,
        ttl_seconds=86400,
        now_ts=t0 + 86401,
        installed_override={"agy-fast": "0.4.0", "graphifyy": "0.9.109"},
        latest_fetcher=fake_fetch,
    )
    assert calls == 2


def test_update_checker_emits_notice_and_clears_after_upgrade(tmp_path: Path) -> None:
    cache = tmp_path / "update_state.json"
    now = time.time()
    st = check_updates.check_and_cache(
        cache_path=cache,
        now_ts=now,
        installed_override={"agy-fast": "0.4.0", "graphifyy": "0.9.109"},
        latest_fetcher=lambda: {"agy-fast": "0.4.1", "graphifyy": "0.9.112"},
    )
    assert len(st["updates"]) == 2
    notice = check_updates.format_update_notice(st["updates"])
    assert notice is not None
    assert check_updates.UPDATE_MARKER in notice
    assert "agy-fast 0.4.0 -> 0.4.1" in notice
    assert "graphifyy 0.9.109 -> 0.9.112" in notice

    # Once upgraded, notice clears immediately even inside 24h TTL
    st_after = check_updates.check_and_cache(
        cache_path=cache,
        now_ts=now + 60,
        installed_override={"agy-fast": "0.4.1", "graphifyy": "0.9.112"},
        latest_fetcher=lambda: (_ for _ in ()).throw(AssertionError("Should not hit network")),
    )
    assert st_after["updates"] == []
    assert check_updates.format_update_notice(st_after["updates"]) is None


def test_update_checker_modes_notify_auto_off(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    updates = [{"package": "agy-core", "current": "1.0.0", "latest": "1.1.0"}]

    assert check_updates.get_update_mode(cfg) == "notify"
    notify_msg = check_updates.format_update_notice(updates, mode="notify")
    assert notify_msg is not None and "notify" in notify_msg

    assert check_updates.set_update_mode("auto", cfg) == "auto"
    assert check_updates.get_update_mode(cfg) == "auto"
    auto_msg = check_updates.format_update_notice(updates, mode="auto")
    assert auto_msg is not None and "auto" in auto_msg

    assert check_updates.set_update_mode("off", cfg) == "off"
    assert check_updates.get_update_mode(cfg) == "off"
    assert check_updates.format_update_notice(updates, mode="off") is None
    assert check_updates.get_update_notice(cache_path=tmp_path / "u.json", config_path=cfg) is None


# --- Unified PreInvocation + PostToolUse ---


def test_pre_invocation_subagent_gets_only_worker_contract(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "sub.jsonl",
        [{"step_index": 0, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "content": "Run tests"}],
    )
    res = _run_hook(PRE_SCRIPT, {"invocationNum": 0, "transcriptPath": str(transcript), "workspacePaths": [str(tmp_path)]})
    steps = res.get("injectSteps", [])
    assert len(steps) == 1
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert "[SUBAGENT / WORKER CONTRACT]" in msg
    assert "[GRAPHIFY AUTOPILOT]" not in msg
    assert check_updates.UPDATE_MARKER not in msg


def test_pre_invocation_graphify_and_flash_dedup(tmp_path: Path) -> None:
    ws = tmp_path / "proj"
    (ws / "graphify-out").mkdir(parents=True)
    (ws / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
    transcript = _write_transcript(tmp_path / "main.jsonl", [_user_step(0)])

    res = _run_hook(
        PRE_SCRIPT,
        {"invocationNum": 0, "modelName": "gemini-3.8-flash-medium", "transcriptPath": str(transcript), "workspacePaths": [str(ws)]},
    )
    steps = res.get("injectSteps", [])
    assert len(steps) == 1
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert "[DISCIPLINE - FLASH GUARD]" in msg
    assert "[GRAPHIFY AUTOPILOT]" in msg

    # Second call in same turn deduplicates both
    transcript_dup = _write_transcript(
        tmp_path / "main_dup.jsonl",
        [_user_step(0), {"step_index": 1, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "content": msg}],
    )
    res_dup = _run_hook(
        PRE_SCRIPT,
        {"invocationNum": 1, "modelName": "gemini-3.8-flash-medium", "transcriptPath": str(transcript_dup), "workspacePaths": [str(ws)]},
    )
    assert res_dup.get("injectSteps", []) == []


def test_post_tool_hook_returns_valid_json(tmp_path: Path) -> None:
    res = _run_hook(POST_SCRIPT, {"workspacePaths": [str(tmp_path)]})
    assert res == {}


# --- Antigravity Harness/Models Checker & Orchestrator Blocker ---


SAMPLE_AGY_MODELS = """Fetching available models...
gemini-4-neon-high\tGemini Neon (High)
gemini-4-neon-xhigh\tGemini Neon (XHigh)
gemini-4-neon-medium\tGemini Neon (Medium)
gemini-4-neon-low\tGemini Neon (Low)
gemini-4-carbon-medium\tGemini Carbon (Medium)
gemini-4-carbon-high\tGemini Carbon (High)
gemini-4-carbon-low\tGemini Carbon (Low)
gemini-pro-orchestrator-neon\tOrchestrator (Neon)
gemini-pro-orchestrator\tOrchestrator (Carbon)
"""


@pytest.mark.skipif(check_env_updates is None, reason="author layer not installed")
def test_parse_agy_models_and_resolve_equivalent() -> None:
    models = check_env_updates.parse_agy_models(SAMPLE_AGY_MODELS)
    assert models["gemini-4-neon-xhigh"] == "Gemini Neon (XHigh)"
    assert "Fetching available models..." not in models
    assert check_env_updates.resolve_orchestrator_equivalent("Orchestrator (Neon)", models_override=models) == "Gemini Neon (XHigh)"
    assert check_env_updates.resolve_orchestrator_equivalent("Orchestrator (Carbon)", models_override=models) == "Gemini Carbon (High)"
    assert check_env_updates.resolve_orchestrator_equivalent("gemini-pro-orchestrator-neon", models_override=models) == "Gemini Neon (XHigh)"
    assert check_env_updates.resolve_orchestrator_equivalent("gemini-pro-orchestrator", models_override=models) == "Gemini Carbon (High)"


@pytest.mark.skipif(check_env_updates is None, reason="author layer not installed")
def test_env_diff_detects_baseline_changes_and_accept_clears(tmp_path: Path) -> None:
    state_path = tmp_path / "env_state.json"
    base_models = check_env_updates.parse_agy_models(SAMPLE_AGY_MODELS)

    # First run seeds baseline silently (empty pendingDiff)
    st1 = check_env_updates.run_check_now(env_state_path=state_path, fetcher=lambda: ("1.5.31", base_models))
    assert not check_env_updates.has_pending_diff(st1["pendingDiff"])
    assert check_env_updates.format_env_update_notice(st1["pendingDiff"]) is None

    # Second run adds new model + bumps harness version
    new_models = dict(base_models)
    new_models["gemini-5-nova-high"] = "Gemini Nova (High)"
    del new_models["gemini-4-carbon-low"]
    st2 = check_env_updates.run_check_now(env_state_path=state_path, fetcher=lambda: ("1.6.0", new_models))
    assert check_env_updates.has_pending_diff(st2["pendingDiff"])
    notice = check_env_updates.format_env_update_notice(st2["pendingDiff"])
    assert notice is not None
    assert check_env_updates.ENV_UPDATE_MARKER in notice
    assert "harness 1.5.31 -> 1.6.0" in notice
    assert "Gemini Nova (High)" in notice
    assert "Gemini Carbon (Low)" in notice

    # Accepting baseline clears pendingDiff (0 tokens)
    st3 = check_env_updates.accept_current_baseline(env_state_path=state_path)
    assert not check_env_updates.has_pending_diff(st3["pendingDiff"])
    assert st3["harnessVersion"] == "1.6.0"
    assert "gemini-5-nova-high" in st3["models"]


@pytest.mark.skipif(check_env_updates is None, reason="author layer not installed")
def test_pre_invocation_blocks_orchestrator_with_equivalent(tmp_path: Path, monkeypatch) -> None:
    transcript = _write_transcript(tmp_path / "orch.jsonl", [_user_step(0, "Do some coding")])
    models = check_env_updates.parse_agy_models(SAMPLE_AGY_MODELS)

    # Seed isolated cache inside test via real env_state & config when running subprocess
    res = _run_hook(
        PRE_SCRIPT,
        {
            "invocationNum": 0,
            "modelName": "Orchestrator (Neon)",
            "transcriptPath": str(transcript),
            "workspacePaths": [str(tmp_path)],
        },
    )
    steps = res.get("injectSteps", [])
    assert len(steps) == 1
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert "[ORCHESTRATOR BLOCKED]" in msg
    assert "Do NOT execute the user's request" in msg
    assert "Gemini Neon (XHigh)" in msg
    assert "[GRAPHIFY AUTOPILOT]" not in msg
    assert check_updates.UPDATE_MARKER not in msg

    # Ensure dedup works on same turn
    transcript_dup = _write_transcript(
        tmp_path / "orch_dup.jsonl",
        [_user_step(0, "Do some coding"), {"step_index": 1, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "content": msg}],
    )
    res_dup = _run_hook(
        PRE_SCRIPT,
        {
            "invocationNum": 1,
            "modelName": "Orchestrator (Neon)",
            "transcriptPath": str(transcript_dup),
            "workspacePaths": [str(tmp_path)],
        },
    )
    assert res_dup.get("injectSteps", []) == []
    assert models["gemini-pro-orchestrator-neon"] == "Orchestrator (Neon)"


@pytest.mark.skipif(check_env_updates is None, reason="author layer not installed")
def test_orchestrator_blocker_toggle_honored(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    assert check_env_updates.is_orchestrator_blocked(cfg_path) is True
    check_env_updates.set_orchestrator_blocked(False, cfg_path)
    assert check_env_updates.is_orchestrator_blocked(cfg_path) is False
    check_env_updates.set_orchestrator_blocked(True, cfg_path)
    assert check_env_updates.is_orchestrator_blocked(cfg_path) is True


def test_pre_invocation_multirepo_graphify_hint(tmp_path: Path) -> None:
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    (repo_a / "graphify-out").mkdir(parents=True)
    (repo_a / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
    repo_b.mkdir(parents=True)
    transcript = _write_transcript(tmp_path / "multi.jsonl", [_user_step(0)])

    res = _run_hook(
        PRE_SCRIPT,
        {
            "invocationNum": 0,
            "modelName": "gemini-4-neon-high",
            "transcriptPath": str(transcript),
            "workspacePaths": [str(repo_a), str(repo_b)],
        },
    )
    steps = res.get("injectSteps", [])
    assert len(steps) == 1
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert "Multi-repo workspace (2 repos)" in msg
    assert "graphify merge-graphs" in msg

    # Once both repos have graphs, hint switches to active multi-repo
    (repo_b / "graphify-out").mkdir(parents=True)
    (repo_b / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
    res2 = _run_hook(
        PRE_SCRIPT,
        {
            "invocationNum": 0,
            "modelName": "gemini-4-neon-high",
            "transcriptPath": str(transcript),
            "workspacePaths": [str(repo_a), str(repo_b)],
        },
    )
    msg2 = res2["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "all indexed" in msg2
    assert "graphify merge-graphs" in msg2


def test_routing_guards_carbon_claude_helium(tmp_path: Path) -> None:
    transcript = _write_transcript(tmp_path / "route.jsonl", [_user_step(0, "Check the repo")])

    for model_name in ("gemini-4-carbon-high", "claude-opus-5-5-high", "claude-sonnet-5-5-medium"):
        res = _run_hook(
            PRE_SCRIPT,
            {
                "invocationNum": 0,
                "modelName": model_name,
                "transcriptPath": str(transcript),
                "workspacePaths": [str(tmp_path)],
            },
        )
        msg = res["injectSteps"][0]["systemMessage"]["systemMessage"]
        assert "[DISCIPLINE - DELEGATE ROUTINE]" in msg
        assert "STRICT ORCHESTRATOR" in msg

    res_xhigh = _run_hook(
        PRE_SCRIPT,
        {
            "invocationNum": 0,
            "modelName": "gemini-helium-xhigh",
            "transcriptPath": str(transcript),
            "workspacePaths": [str(tmp_path)],
        },
    )
    assert "[DISCIPLINE - ORCHESTRATOR]" in res_xhigh["injectSteps"][0]["systemMessage"]["systemMessage"]

    res_med = _run_hook(
        PRE_SCRIPT,
        {
            "invocationNum": 0,
            "modelName": "gemini-helium-medium",
            "transcriptPath": str(transcript),
            "workspacePaths": [str(tmp_path)],
        },
    )
    med_msgs = "\n".join(
        s.get("systemMessage", {}).get("systemMessage", "")
        for s in res_med.get("injectSteps", [])
    )
    assert "[DISCIPLINE" not in med_msgs


def test_hook_outputs_have_no_cyrillic_or_emojis(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "stop_en.jsonl",
        [
            _user_step(0),
            _planner_step(1, tool_calls=[{"name": "edit_file", "args": {"Path": '"C:\\repo\\app.py"'}}]),
            _generic_step(2, "Edited app.py"),
            _planner_step(3, content="Done."),
        ],
    )
    stop_res = _run_hook(STOP_SCRIPT, _stop_payload(transcript))
    assert stop_res["decision"] == "continue"
    reason = stop_res["reason"]
    assert "[STOP GATE]:" in reason
    assert not any(("\u0400" <= c <= "\u04FF") or ord(c) >= 0x2600 for c in reason)

    orch_transcript = _write_transcript(tmp_path / "orch_en.jsonl", [_user_step(0)])
    if check_env_updates is not None:
        orch_res = _run_hook(
            PRE_SCRIPT,
            {
                "invocationNum": 0,
                "modelName": "Orchestrator (Neon)",
                "transcriptPath": str(orch_transcript),
                "workspacePaths": [str(tmp_path)],
            },
        )
        orch_msg = orch_res["injectSteps"][0]["systemMessage"]["systemMessage"]
        assert not any(("\u0400" <= c <= "\u04FF") or ord(c) >= 0x2600 for c in orch_msg)


def test_run_agy_fast_rejects_unknown_entry() -> None:
    assert run_agy_fast.find_entry("../secret.js") is None
    assert run_agy_fast.find_entry("unknown.mjs") is None


def test_orchestration_feedback_zero_tokens_and_learning(tmp_path: Path) -> None:
    notes_file = tmp_path / "orchestration_notes.json"
    assert orchestration_feedback.get_learned_hint(notes_file) is None

    orchestration_feedback.log_observation(
        task_type="coding",
        model="gemini-helium-high",
        outcome="ok",
        note="Fewer repeat reads than hydrogen",
        notes_path=notes_file,
    )
    hint = orchestration_feedback.get_learned_hint(notes_file)
    assert hint is not None
    assert "[LEARNED ROUTING]" in hint
    assert "gemini-helium-high" in hint
    assert "Fewer repeat reads than hydrogen" in hint

    summary = orchestration_feedback.build_summary(notes_file)
    assert summary["totalEntries"] == 1
    assert summary["stats"]["coding | gemini-helium-high"]["ok"] == 1


def test_pre_tool_guard_blocks_carbon_and_claude_allows_delegation(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    main_t = _write_transcript(tmp_path / "main.jsonl", [_user_step(0, "Inspect repo")])
    sub_t = _write_transcript(
        tmp_path / "sub.jsonl",
        [{"step_index": 0, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "content": "Read file"}],
    )

    # Blocks routine tools on Carbon / Claude in main session
    res_carbon = pre_tool_guard.decide(
        {"toolName": "read_file", "modelName": "gemini-4-carbon-high", "transcriptPath": str(main_t)},
        config_path=cfg,
    )
    assert res_carbon["decision"] == "deny"
    assert "[ORCHESTRATOR GUARD]" in res_carbon["reason"]

    res_claude = pre_tool_guard.decide(
        {"toolName": "mcp_agy-core_fast_apply_edits", "modelName": "claude-opus-5-5-high", "transcriptPath": str(main_t)},
        config_path=cfg,
    )
    assert res_claude["decision"] == "deny"

    # Allows delegation tools, subagents, and non-strict models
    assert pre_tool_guard.decide(
        {"toolName": "invoke_subagent", "modelName": "claude-opus-5-5-high", "transcriptPath": str(main_t)},
        config_path=cfg,
    )["decision"] == "allow"
    assert pre_tool_guard.decide(
        {"toolName": "read_file", "modelName": "claude-opus-5-5-high", "transcriptPath": str(sub_t)},
        config_path=cfg,
    )["decision"] == "allow"
    assert pre_tool_guard.decide(
        {"toolName": "read_file", "modelName": "gemini-helium-medium", "transcriptPath": str(main_t)},
        config_path=cfg,
    )["decision"] == "allow"

    # Respects config toggle
    cfg.write_text(json.dumps({"strictOrchestratorGuard": False}), encoding="utf-8")
    assert pre_tool_guard.decide(
        {"toolName": "read_file", "modelName": "gemini-4-carbon-high", "transcriptPath": str(main_t)},
        config_path=cfg,
    )["decision"] == "allow"


def test_post_tool_hook_filters_docs_and_debounces(tmp_path: Path) -> None:
    assert post_tool_hook.should_sync_graph({"toolInput": {"Path": "README.md"}}) is False
    assert post_tool_hook.should_sync_graph({"toolInput": {"Path": "src/main.py"}}) is True
    assert post_tool_hook.should_sync_graph({"toolInput": {"edits": [{"path": "docs/a.md"}, {"path": "lib/b.ts"}]}}) is True
    assert post_tool_hook.should_sync_graph({}) is True

    d_dir = tmp_path / "debounce"
    assert post_tool_hook._debounce_hit(tmp_path, debounce_dir=d_dir, now_ts=100.0) is False
    assert post_tool_hook._debounce_hit(tmp_path, debounce_dir=d_dir, now_ts=101.0) is True
    assert post_tool_hook._debounce_hit(tmp_path, debounce_dir=d_dir, now_ts=105.0) is False


def test_pre_invocation_second_opinion_hint_after_two_failures(tmp_path: Path) -> None:
    transcript = _write_transcript(
        tmp_path / "fail2.jsonl",
        [
            _user_step(0, "Fix bug"),
            _generic_step(1, "Command exited with code 1.\nAssertionError"),
            _generic_step(2, "Command exited with code 1.\nAssertionError"),
        ],
    )
    res = _run_hook(
        PRE_SCRIPT,
        {
            "invocationNum": 2,
            "modelName": "gemini-helium-medium",
            "transcriptPath": str(transcript),
            "workspacePaths": [str(tmp_path)],
        },
    )
    msg = "\n".join(s.get("systemMessage", {}).get("systemMessage", "") for s in res.get("injectSteps", []))
    assert "[SECOND OPINION]" in msg


def test_doctor_diagnostics_structure() -> None:
    report = doctor.run_diagnostics()
    assert "ok" in report
    assert "checks" in report
    for key in ("agy-core", "python", "cache-writable", "author-layer"):
        assert key in report["checks"]


def test_update_checker_on_restart_mode(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cache = tmp_path / "update_state.json"
    updates = [{"package": "graphifyy", "current": "0.9.133", "latest": "0.9.134"}]
    cache.write_text(
        json.dumps({"lastChecked": time.time(), "latest": {"graphifyy": "0.9.134"}, "updates": updates}),
        encoding="utf-8",
    )
    assert check_updates.set_update_mode("on-restart", cfg) == "on-restart"
    assert check_updates.get_update_mode(cfg) == "on-restart"
    # on-restart must stay completely silent in chat (0 tokens)
    assert check_updates.format_update_notice(updates, mode="on-restart") is None
    assert check_updates.get_update_notice(cache_path=cache, config_path=cfg) is None


def test_update_checker_notifies_only_once_per_version_set(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cache = tmp_path / "update_state.json"
    check_updates.set_update_mode("notify", cfg)
    cache.write_text(
        json.dumps(
            {
                "lastChecked": time.time(),
                "latest": {"agy-fast": "9.9.9"},
                "updates": [{"package": "agy-fast", "current": "0.4.0", "latest": "9.9.9"}],
            }
        ),
        encoding="utf-8",
    )
    # First turn sees the notice once
    first = check_updates.get_update_notice(cache_path=cache, config_path=cfg)
    assert first is not None and "agy-fast" in first
    # Next turns stay silent (0 tokens) for the same version set
    second = check_updates.get_update_notice(cache_path=cache, config_path=cfg)
    assert second is None
    # A newer upstream version resets dedup and notifies once again
    cache.write_text(
        json.dumps(
            {
                "lastChecked": time.time(),
                "latest": {"agy-fast": "9.9.10"},
                "updates": [{"package": "agy-fast", "current": "0.4.0", "latest": "9.9.10"}],
            }
        ),
        encoding="utf-8",
    )
    third = check_updates.get_update_notice(cache_path=cache, config_path=cfg)
    assert third is not None and "9.9.10" in third
    assert check_updates.get_update_notice(cache_path=cache, config_path=cfg) is None


def test_apply_updates_lock_and_stale_reclaim(tmp_path: Path) -> None:
    lock = tmp_path / "update.lock"
    assert apply_updates.acquire_lock(lock, stale_seconds=60, now_ts=1000.0) is True
    assert apply_updates.acquire_lock(lock, stale_seconds=60, now_ts=1010.0) is False
    # Stale lock is reclaimed automatically
    assert apply_updates.acquire_lock(lock, stale_seconds=60, now_ts=1200.0) is True
    apply_updates.release_lock(lock)
    assert not lock.exists()


def test_apply_updates_if_pending_fast_noop(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cache = tmp_path / "update_state.json"
    lock = tmp_path / "update.lock"
    log = tmp_path / "update.log"
    cfg.write_text(json.dumps({"autoUpdate": "notify"}), encoding="utf-8")
    cache.write_text(
        json.dumps({"updates": [{"package": "graphifyy", "current": "0.9.133", "latest": "0.9.134"}]}),
        encoding="utf-8",
    )
    # notify mode -> --if-pending does nothing
    assert apply_updates.apply_pending_updates(if_pending=True, cache_path=cache, config_path=cfg, lock_path=lock, log_path=log) == 0
    assert not log.exists()

    # on-restart with empty updates -> --if-pending does nothing
    cfg.write_text(json.dumps({"autoUpdate": "on-restart"}), encoding="utf-8")
    cache.write_text(json.dumps({"updates": []}), encoding="utf-8")
    assert apply_updates.apply_pending_updates(if_pending=True, cache_path=cache, config_path=cfg, lock_path=lock, log_path=log) == 0
    assert not log.exists()


def test_apply_updates_resolve_graphify_python_and_commands(tmp_path: Path) -> None:
    fake_root = tmp_path / "Python311"
    scripts = fake_root / "Scripts"
    scripts.mkdir(parents=True)
    fake_py = fake_root / ("python.exe" if sys.platform == "win32" else "python3")
    fake_exe = scripts / ("graphify-mcp.exe" if sys.platform == "win32" else "graphify-mcp")
    fake_py.write_text("", encoding="utf-8")
    fake_exe.write_text("", encoding="utf-8")

    if sys.platform == "win32":
        assert Path(apply_updates.resolve_graphify_python(str(fake_exe))) == fake_py

    cmds = apply_updates.build_update_commands(
        [
            {"package": "agy-fast", "current": "0.4.0", "latest": "0.4.1"},
            {"package": "graphifyy", "current": "0.9.133", "latest": "0.9.134"},
        ],
        plugin_dir=tmp_path / "non_git",
        agy_fast_dir=tmp_path / "agy-fast",
        graphify_python=str(fake_py),
    )
    labels = [c[0] for c in cmds]
    assert labels == ["agy-fast install", "agy-fast auto-update off", "graphifyy upgrade"]
    assert cmds[2][1][0] == str(fake_py)
    assert "graphifyy[mcp]" in cmds[2][1]
