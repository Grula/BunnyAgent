"""Hooks: the user's shell commands at fixed points of a run (core/agent/hooks.py)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import bunnyagent.core  # noqa: F401  (registers the built-in tools)
from bunnyagent.core.agent import hooks, loop
from bunnyagent.core.agent.context import AgentContext
from bunnyagent.core.agent.hooks import (
    MAX_STOP_CONTINUATIONS,
    HookOutcome,
    add_hook_feedback,
    describe_hooks,
    load_hooks,
    parse_hooks,
    run_hooks,
)
from bunnyagent.core.agent.tools.registry import ToolRegistry
from bunnyagent.core.event import AgentEvent, EventType


@pytest.fixture
def user_file(monkeypatch, tmp_path) -> Path:
    """The user's hooks file, in a temporary home; the parse cache starts empty."""
    path = tmp_path / "home" / ".bunnyagent" / "hooks.json"
    monkeypatch.setattr(hooks, "user_hooks_path", lambda: path)
    hooks._cache.clear()
    return path


@pytest.fixture
def workspace(tmp_path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    return folder


def _write(path: Path, config: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config), encoding="utf-8")


def _config(event: str, command: str, matcher: str = "", timeout: int | None = None) -> dict:
    spec: dict = {"type": "command", "command": command}
    if timeout is not None:
        spec["timeout"] = timeout
    return {"hooks": {event: [{"matcher": matcher, "hooks": [spec]}]}}


def _ctx(workspace: Path, registry: ToolRegistry | None = None, **kwargs) -> AgentContext:
    ctx = AgentContext(workspace=workspace, tool_registry=registry or ToolRegistry(), **kwargs)
    ctx.metadata["session_id"] = "s1"
    return ctx


def _infos(bus_events: list[AgentEvent]) -> list[str]:
    return [e.data["message"] for e in bus_events if e.type == EventType.AGENT_INFO]


def _recording(ctx: AgentContext) -> list[AgentEvent]:
    seen: list[AgentEvent] = []

    async def record(event: AgentEvent) -> None:
        seen.append(event)

    ctx.event_bus.subscribe(record)
    return seen


# ── The hooks file ────────────────────────────────────────────────────────────────


def test_claude_code_blocks_and_the_bare_event_map_both_parse():
    block = {"PreToolUse": [{"matcher": "bash", "hooks": [{"type": "command", "command": "true", "timeout": 5}]}]}
    for data in (block, {"hooks": block}):
        found, problems = parse_hooks(data, "project")
        assert problems == []
        assert [(h.event, h.matcher, h.command, h.timeout, h.source) for h in found] == [
            ("PreToolUse", "bash", "true", 5, "project")
        ]


def test_problems_are_named_and_the_rest_still_loads():
    found, problems = parse_hooks(
        {
            "hooks": {
                "BeforeEverything": [],
                "PreToolUse": [
                    {"matcher": "(", "hooks": [{"command": "true"}]},
                    {"hooks": [{"type": "prompt", "prompt": "x"}, {"command": ""}, {"command": "true", "timeout": 0}]},
                    {"matcher": "edit|write", "hooks": [{"command": "echo ok", "timeout": 9000}]},
                ],
                "Stop": "not a list",
            }
        }
    )
    assert [(h.matcher, h.command, h.timeout) for h in found] == [("edit|write", "echo ok", hooks.MAX_TIMEOUT)]
    text = "\n".join(problems)
    for expected in (
        "unknown event 'BeforeEverything'",
        "not a valid regular expression",
        "only {",
        "has no command",
        "timeout must be",
        "Stop: expected a list",
    ):
        assert expected in text
    assert parse_hooks(["not", "an", "object"])[1]


def test_matchers_match_whole_tool_names_ignoring_case():
    hook = hooks.Hook("PreToolUse", "true", "edit|write")
    assert hook.matches("edit") and hook.matches("Write")
    assert not hook.matches("edit_notebook") and not hook.matches("bash")
    assert hooks.Hook("PreToolUse", "true", "*").matches("anything")
    assert hooks.Hook("PreToolUse", "true", "").matches("anything")
    assert hooks.Hook("Stop", "true", "bash").matches(None)  # no tool to match on


def test_user_hooks_come_first_and_edits_are_picked_up(user_file, workspace):
    _write(user_file, _config("Stop", "echo user"))
    _write(workspace / ".bunnyagent" / "hooks.json", _config("Stop", "echo project"))
    assert [(h.command, h.source) for h in load_hooks(workspace)[0]] == [
        ("echo user", "user"),
        ("echo project", "project"),
    ]
    _write(user_file, _config("Stop", "echo changed, and longer"))
    assert load_hooks(workspace)[0][0].command == "echo changed, and longer"
    user_file.unlink()
    assert [h.command for h in load_hooks(workspace)[0]] == ["echo project"]


def test_a_broken_file_is_a_problem_not_a_crash(user_file, workspace):
    user_file.parent.mkdir(parents=True)
    user_file.write_text("{ nope", encoding="utf-8")
    found, problems = load_hooks(workspace)
    assert found == [] and "not valid JSON" in problems[0]
    assert "! " in describe_hooks(workspace)


def test_describe_lists_the_hooks(user_file, workspace):
    assert "No hooks are set." in describe_hooks(workspace)
    _write(user_file, _config("PreToolUse", "./check.sh", matcher="bash", timeout=7))
    assert "- PreToolUse [bash] (user, 7 s): ./check.sh" in describe_hooks(workspace)


# ── Running hooks ────────────────────────────────────────────────────────────────


async def test_a_hook_reads_the_event_on_stdin_in_the_workspace(user_file, workspace):
    _write(user_file, _config("PreToolUse", 'cat > seen.json; echo "$BUNNY_PROJECT_DIR|$BUNNY_HOOK_EVENT" > env.txt'))
    ctx = _ctx(workspace, current_agent="engineer")
    outcome = await run_hooks(
        "PreToolUse", ctx, {"tool_name": "bash", "tool_input": {"command": "ls"}}, tool_name="bash"
    )
    assert outcome == HookOutcome()
    seen = json.loads((workspace / "seen.json").read_text(encoding="utf-8"))
    assert seen == {
        "session_id": "s1",
        "cwd": str(workspace),
        "hook_event_name": "PreToolUse",
        "agent": "engineer",
        "tool_name": "bash",
        "tool_input": {"command": "ls"},
    }
    assert (workspace / "env.txt").read_text(encoding="utf-8").strip() == f"{workspace}|PreToolUse"


async def test_exit_2_blocks_with_stderr_as_the_reason(user_file, workspace):
    _write(user_file, _config("PreToolUse", "echo 'no force pushes' >&2; exit 2", matcher="bash"))
    ctx = _ctx(workspace)
    seen = _recording(ctx)
    outcome = await run_hooks("PreToolUse", ctx, {}, tool_name="bash")
    assert outcome.blocked and outcome.block_reason == "no force pushes"
    assert _infos(seen) == ["🪝 PreToolUse hook blocked bash: no force pushes"]
    assert not (await run_hooks("PreToolUse", ctx, {}, tool_name="read")).blocked  # matcher


async def test_a_failing_or_slow_hook_is_only_a_notice(user_file, workspace):
    _write(
        user_file,
        {
            "hooks": {
                "Stop": [
                    {"hooks": [{"command": "echo broken >&2; exit 1"}]},
                    {"hooks": [{"command": "sleep 5", "timeout": 1}]},
                ]
            }
        },
    )
    ctx = _ctx(workspace)
    seen = _recording(ctx)
    outcome = await run_hooks("Stop", ctx, {})
    assert not outcome.blocked and outcome.stop_reason is None
    infos = _infos(seen)
    assert any("failed (exit 1): broken" in info for info in infos)
    assert any("timed out after 1 s" in info for info in infos)


async def test_json_output_decides_permission_context_and_stopping(user_file, workspace):
    def says(data: dict) -> dict:
        return {"hooks": [{"command": f"echo '{json.dumps(data)}'"}]}

    _write(
        user_file,
        {
            "PreToolUse": [
                says({"hookSpecificOutput": {"permissionDecision": "allow", "additionalContext": "lint is clean"}}),
                says({"hookSpecificOutput": {"permissionDecision": "ask"}, "systemMessage": "careful"}),
            ]
        },
    )
    ctx = _ctx(workspace)
    seen = _recording(ctx)
    outcome = await run_hooks("PreToolUse", ctx, {}, tool_name="edit")
    assert outcome.permission == "ask" and not outcome.blocked  # ask beats allow
    assert outcome.context == "lint is clean"
    assert "🪝 careful" in _infos(seen)

    _write(
        user_file,
        {
            "PreToolUse": [
                says({"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "frozen"}})
            ]
        },
    )
    outcome = await run_hooks("PreToolUse", ctx, {}, tool_name="edit")
    assert outcome.permission == "deny" and outcome.block_reason == "frozen"

    _write(user_file, {"Stop": [says({"decision": "block", "reason": "tests fail"})]})
    assert (await run_hooks("Stop", ctx, {})).block_reason == "tests fail"

    _write(user_file, {"PostToolUse": [says({"continue": False, "stopReason": "budget"})]})
    assert (await run_hooks("PostToolUse", ctx, {}, tool_name="edit")).stop_reason == "budget"


async def test_plain_stdout_is_context_only_for_the_prompt(user_file, workspace):
    _write(
        user_file,
        {
            "UserPromptSubmit": [{"hooks": [{"command": "echo 'branch: main'"}]}],
            "PostToolUse": [{"hooks": [{"command": "echo 'just a log line'"}]}],
        },
    )
    ctx = _ctx(workspace)
    assert (await run_hooks("UserPromptSubmit", ctx, {"prompt": "hi"})).context == "branch: main"
    assert (await run_hooks("PostToolUse", ctx, {}, tool_name="edit")).context == ""


def test_feedback_is_appended_to_any_kind_of_result():
    outcome = HookOutcome(block_reason="ruff: 2 errors")
    assert add_hook_feedback("done", outcome) == "done\n\n[From the user's own PostToolUse hook] ruff: 2 errors"
    assert add_hook_feedback([{"type": "image_url"}], outcome)[-1] == {
        "type": "text",
        "text": "[From the user's own PostToolUse hook] ruff: 2 errors",
    }
    assert (
        add_hook_feedback({"ok": True}, outcome)["hook_feedback"]
        == "[From the user's own PostToolUse hook] ruff: 2 errors"
    )
    assert add_hook_feedback("done", HookOutcome()) == "done"


# ── Tool calls ───────────────────────────────────────────────────────────────────


def _tool_registry(calls: list[dict], *, requires_permission: bool = False) -> ToolRegistry:
    reg = ToolRegistry()

    @reg.register(
        "touch",
        "Write a note",
        {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]},
        requires_permission=requires_permission,
    )
    async def touch(note: str) -> str:
        calls.append({"note": note})
        return f"wrote {note}"

    return reg


async def test_a_blocking_pre_hook_stops_the_call_before_it_runs(user_file, workspace):
    _write(user_file, _config("PreToolUse", "echo 'not on Fridays' >&2; exit 2", matcher="touch"))
    calls: list[dict] = []
    ctx = _ctx(workspace, _tool_registry(calls))
    result = await ctx.tool_registry.execute("touch", {"note": "x"}, ctx)
    assert result == "Error: a PreToolUse hook blocked this call: not on Fridays"
    assert calls == []


async def test_allow_skips_the_confirmation_but_not_a_profile_deny(user_file, workspace):
    _write(user_file, _config("PreToolUse", """echo '{"hookSpecificOutput": {"permissionDecision": "allow"}}'"""))
    calls: list[dict] = []
    asked: list[str] = []

    async def refuse(name, arguments):
        asked.append(name)
        return False

    ctx = _ctx(workspace, _tool_registry(calls, requires_permission=True), confirm_callback=refuse)
    assert await ctx.tool_registry.execute("touch", {"note": "x"}, ctx) == "wrote x"
    assert asked == []
    ctx.tool_permissions = {"touch": "deny"}
    assert "disabled" in str(await ctx.tool_registry.execute("touch", {"note": "y"}, ctx))
    assert calls == [{"note": "x"}]


async def test_ask_asks_every_time_and_refuses_with_no_one_to_ask(user_file, workspace):
    _write(user_file, _config("PreToolUse", """echo '{"hookSpecificOutput": {"permissionDecision": "ask"}}'"""))
    calls: list[dict] = []
    asked: list[str] = []

    async def approve(name, arguments):
        asked.append(name)
        return True

    ctx = _ctx(workspace, _tool_registry(calls), confirm_callback=approve)
    ctx.approved_tools.add("touch")
    await ctx.tool_registry.execute("touch", {"note": "x"}, ctx)
    await ctx.tool_registry.execute("touch", {"note": "y"}, ctx)
    assert asked == ["touch", "touch"] and len(calls) == 2

    ctx.confirm_callback = None
    result = str(await ctx.tool_registry.execute("touch", {"note": "z"}, ctx))
    assert "no one can be asked" in result and len(calls) == 2


async def test_post_hook_output_reaches_the_agent_with_the_result(user_file, workspace):
    _write(user_file, _config("PostToolUse", "cat > post.json; echo 'formatted the file' >&2; exit 2", "touch"))
    ctx = _ctx(workspace, _tool_registry([]))
    result = await ctx.tool_registry.execute("touch", {"note": "x"}, ctx)
    assert result == "wrote x\n\n[From the user's own PostToolUse hook] formatted the file"
    seen = json.loads((workspace / "post.json").read_text(encoding="utf-8"))
    assert seen["tool_input"] == {"note": "x"} and seen["tool_response"] == "wrote x"


async def test_continue_false_ends_the_run(user_file, workspace):
    _write(user_file, _config("PostToolUse", """echo '{"continue": false, "stopReason": "enough"}'"""))
    ctx = _ctx(workspace, _tool_registry([]))
    await ctx.tool_registry.execute("touch", {"note": "x"}, ctx)
    assert ctx.cancelled and ctx.metadata["_hook_stop_reason"] == "Stopped by a hook: enough"


async def test_no_hooks_change_nothing(user_file, workspace):
    calls: list[dict] = []
    ctx = _ctx(workspace, _tool_registry(calls))
    assert await ctx.tool_registry.execute("touch", {"note": "x"}, ctx) == "wrote x"


# ── A whole run ──────────────────────────────────────────────────────────────────


def _text_stream(text: str):
    async def stream():
        delta = SimpleNamespace(content=text, tool_calls=None, reasoning_content=None)
        yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")], usage=None)

    return stream()


@pytest.fixture
def fake_model(monkeypatch):
    """The model's replies, in order; the requests it got are collected."""
    state = SimpleNamespace(replies=[], requests=[])

    async def fake_acompletion(**kwargs):
        state.requests.append(kwargs)
        return _text_stream(state.replies.pop(0))

    async def fake_provider(provider_name=None):
        return SimpleNamespace(name="mock", provider_type="openai", api_key="k", base_url="", enabled=True)

    async def no_proxy(*args, **kwargs):
        return ""

    monkeypatch.setattr(loop, "_resolve_provider", fake_provider)
    monkeypatch.setattr(
        loop, "litellm", SimpleNamespace(acompletion=fake_acompletion, exceptions=loop.litellm.exceptions)
    )
    monkeypatch.setattr("bunnyagent.core.proxy.resolve_llm_proxy", no_proxy)
    return state


def _run_ctx(workspace: Path) -> AgentContext:
    ctx = _ctx(workspace)
    ctx.model, ctx.max_iterations = "deepseek-chat", 10
    return ctx


async def test_prompt_context_reaches_the_model_only(user_file, workspace, fake_model):
    _write(user_file, _config("UserPromptSubmit", "echo 'Current branch: main'"))
    fake_model.replies = ["Hi."]
    ctx = _run_ctx(workspace)
    await loop.run_agent(ctx, "Which branch?")
    sent = fake_model.requests[0]["messages"][-1]
    assert sent["role"] == "user"
    assert sent["content"] == "Which branch?\n\n[From the user's own UserPromptSubmit hook] Current branch: main"


async def test_a_blocked_prompt_never_reaches_the_model(user_file, workspace, fake_model):
    _write(user_file, _config("UserPromptSubmit", "echo 'no secrets in prompts' >&2; exit 2"))
    ctx = _run_ctx(workspace)
    seen = _recording(ctx)
    await loop.run_agent(ctx, "my password is hunter2")
    assert fake_model.requests == []
    end = [e for e in seen if e.type == EventType.AGENT_END][-1]
    assert end.data["cancelled"] and end.data["reason"] == "Stopped by a hook: no secrets in prompts"

    # The terminal UI reuses its context: the next run starts normally.
    user_file.unlink()
    fake_model.replies = ["Hello."]
    await loop.run_agent(ctx, "hello")
    assert len(fake_model.requests) == 1


async def test_automatic_turns_and_helpers_skip_the_prompt_hook(user_file, workspace, fake_model):
    _write(user_file, _config("UserPromptSubmit", "exit 2"))
    fake_model.replies = ["Continuing.", "Report."]
    ctx = _run_ctx(workspace)
    ctx.metadata["_automatic_turn"] = True
    await loop.run_agent(ctx, "Continue the active goal")
    helper = _run_ctx(workspace)
    helper.metadata["_sub_agent_depth"] = 1
    await loop.run_agent(helper, "Look into the bug")
    assert len(fake_model.requests) == 2


async def test_a_stop_hook_sends_the_agent_back_a_limited_number_of_times(user_file, workspace, fake_model):
    _write(
        user_file,
        _config("Stop", 'cat >> stops.jsonl; echo >> stops.jsonl; echo "tests still fail" >&2; exit 2'),
    )
    fake_model.replies = [f"Done ({i})." for i in range(MAX_STOP_CONTINUATIONS + 1)]
    ctx = _run_ctx(workspace)
    await loop.run_agent(ctx, "Fix the tests")
    assert len(fake_model.requests) == MAX_STOP_CONTINUATIONS + 1
    notes = [m["content"] for m in ctx.messages if m.get("internal")]
    assert len(notes) == MAX_STOP_CONTINUATIONS
    assert notes[0].startswith("[From the user's own Stop hook] tests still fail")
    lines = [line for line in (workspace / "stops.jsonl").read_text(encoding="utf-8").splitlines() if line]
    payloads = [json.loads(line) for line in lines]
    assert [p["stop_hook_active"] for p in payloads] == [False, True, True, True]
    assert payloads[0]["last_assistant_message"] == "Done (0)."


async def test_helpers_get_subagent_stop(user_file, workspace, fake_model):
    _write(
        user_file,
        {
            "Stop": [{"hooks": [{"command": "exit 2"}]}],
            "SubagentStop": [{"hooks": [{"command": "touch helper-stopped"}]}],
        },
    )
    fake_model.replies = ["Report."]
    helper = _run_ctx(workspace)
    helper.metadata["_sub_agent_depth"] = 1
    await loop.run_agent(helper, "Look into the bug")
    assert len(fake_model.requests) == 1
    assert (workspace / "helper-stopped").exists()


def test_handovers_and_goal_turns_are_not_the_users():
    from bunnyagent.serve.api.prompt import (
        GOAL_CONTINUATION_MESSAGE,
        HANDOVER_PREFIX,
        is_automatic_turn,
    )

    assert is_automatic_turn(f"{HANDOVER_PREFIX}general handed this over")
    assert is_automatic_turn(GOAL_CONTINUATION_MESSAGE)
    assert not is_automatic_turn("Continue")


# ── Settings → Hooks ─────────────────────────────────────────────────────────────


async def test_the_api_saves_checks_and_deletes_the_files(user_file, workspace, monkeypatch):
    from bunnyagent.serve.api import hooks as api

    monkeypatch.setattr("bunnyagent.serve.api.files._require_allowed_path", lambda path, own=None: path)
    user = SimpleNamespace(id=1)

    empty = await api.get_hooks(str(workspace), user)  # type: ignore[arg-type]
    assert [f.exists for f in empty.files] == [False, False] and empty.hooks == []

    text = json.dumps(_config("PreToolUse", "true", matcher="bash"))
    saved = await api.save_hooks(
        api.SaveHooksRequest(scope="project", text=text, workspace=str(workspace)),
        user,  # type: ignore[arg-type]
    )
    assert (workspace / ".bunnyagent" / "hooks.json").read_text(encoding="utf-8") == text + "\n"
    assert [(h.event, h.source) for h in saved.hooks] == [("PreToolUse", "project")]

    with pytest.raises(HTTPException) as bad:
        await api.save_hooks(api.SaveHooksRequest(scope="user", text='{"Nope": []}'), user)  # type: ignore[arg-type]
    assert bad.value.status_code == 422 and "unknown event" in bad.value.detail[0]
    with pytest.raises(HTTPException):
        await api.save_hooks(api.SaveHooksRequest(scope="user", text="{"), user)  # type: ignore[arg-type]
    assert not user_file.exists()

    await api.save_hooks(
        api.SaveHooksRequest(scope="project", text="  ", workspace=str(workspace)),
        user,  # type: ignore[arg-type]
    )
    assert not (workspace / ".bunnyagent" / "hooks.json").exists()
