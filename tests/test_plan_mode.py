"""Plan mode: research only, then a plan the user approves (core/agent/plan_mode.py)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import bunnyagent.core  # noqa: F401  (registers the built-in tools)
from bunnyagent.core.agent import loop
from bunnyagent.core.agent.context import AgentContext
from bunnyagent.core.agent.loop import with_plan_mode_note, with_step_note
from bunnyagent.core.agent.plan_mode import (
    APPROVE,
    REVISE,
    can_ask_for_approval,
    plan_mode_note,
    plan_mode_refusal,
)
from bunnyagent.core.agent.tools.registry import registry
from bunnyagent.core.event import AgentEvent, EventBus, EventType


def _ctx(tmp_path: Path, *, plan_mode: bool = True, approver=None, sub: bool = False) -> AgentContext:
    ctx = AgentContext(workspace=tmp_path, tool_registry=registry.clone(), plan_mode=plan_mode)
    ctx.plan_approval_callback = approver
    if sub:
        ctx.metadata["_sub_agent_depth"] = 1
    return ctx


async def _approve(plan: str) -> str:
    return APPROVE


def _refused(tool: str, arguments: dict, ctx: AgentContext) -> str:
    refusal = plan_mode_refusal(tool, arguments, ctx)
    assert refusal is not None
    return refusal


async def _run_tool(ctx: AgentContext, tool: str, arguments: dict) -> str:
    return str(await ctx.tool_registry.execute(tool, arguments, ctx))


# ── What may run ──────────────────────────────────────────────────────────────────


def test_everything_runs_when_plan_mode_is_off(tmp_path):
    assert plan_mode_refusal("write", {"file_path": "a.txt"}, _ctx(tmp_path, plan_mode=False)) is None


@pytest.mark.parametrize(
    "tool", ["read", "grep", "glob", "code_search", "web_search", "git_diff", "delegate_task", "skill", "molt_diff"]
)
def test_reading_and_research_tools_run(tmp_path, tool):
    assert plan_mode_refusal(tool, {}, _ctx(tmp_path)) is None


@pytest.mark.parametrize(
    "tool",
    [
        "write",
        "edit",
        "run_tests",
        "git_commit",
        "memory_save",
        "image_generate",
        "molt_rollback",
        "todo_add",
        "mcp_github_create_issue",
    ],
)
def test_tools_that_change_something_are_refused(tmp_path, tool):
    refusal = _refused(tool, {}, _ctx(tmp_path, approver=_approve))
    assert refusal.startswith("Error: plan mode is on")
    assert "exit_plan_mode" in refusal


@pytest.mark.parametrize("command", ["git log --oneline | head -20", "ls -la src", "grep -rn foo . 2>/dev/null"])
def test_read_only_commands_run(tmp_path, command):
    assert plan_mode_refusal("bash", {"command": command}, _ctx(tmp_path)) is None


@pytest.mark.parametrize("command", ["rm -rf build", "pytest -q", "ls > files.txt", "echo $(whoami)", "npm install"])
def test_other_commands_are_refused(tmp_path, command):
    assert "read-only commands" in _refused("bash", {"command": command}, _ctx(tmp_path))


def test_helpers_are_told_to_report_and_the_terminal_to_reply(tmp_path):
    assert "in your report" in _refused("write", {}, _ctx(tmp_path, sub=True))
    no_approver = _refused("write", {}, _ctx(tmp_path))
    assert "exit_plan_mode" not in no_approver and "turns plan mode off" in no_approver


async def test_a_refused_call_never_runs_nor_asks(tmp_path):
    asked: list[str] = []

    async def confirm(tool_name, args):
        asked.append(tool_name)
        return True

    ctx = _ctx(tmp_path, approver=_approve)
    ctx.confirm_callback = confirm
    ctx.tool_permissions = {"write": "confirm"}
    result = await _run_tool(ctx, "write", {"file_path": "new.txt", "content": "x"})
    assert result.startswith("Error: plan mode is on")
    assert not (tmp_path / "new.txt").exists()
    assert asked == []


# ── The reminder in every request ─────────────────────────────────────────────────


def test_the_note_fits_who_is_asked(tmp_path):
    assert plan_mode_note(_ctx(tmp_path, plan_mode=False)) == ""
    assert "call exit_plan_mode" in plan_mode_note(_ctx(tmp_path, approver=_approve))
    assert "reply with your plan" in plan_mode_note(_ctx(tmp_path))
    helper = plan_mode_note(_ctx(tmp_path, sub=True))
    assert "In your report" in helper and "ask_question" not in helper


def test_the_note_joins_the_prompt_without_touching_the_history(tmp_path):
    history = [{"role": "system", "content": "sys"}, {"role": "user", "content": "add a flag"}]
    out = with_plan_mode_note(history, _ctx(tmp_path, approver=_approve))
    assert history[-1]["content"] == "add a flag"
    assert len(out) == 2 and out[-1]["content"].startswith("add a flag\n\n[Plan mode]")


def test_an_image_prompt_gets_a_text_block(tmp_path):
    blocks = [{"type": "text", "text": "what is this"}, {"type": "image_url", "image_url": {"url": "data:"}}]
    out = with_plan_mode_note([{"role": "user", "content": blocks}], _ctx(tmp_path))
    assert out[-1]["content"][:2] == blocks and out[-1]["content"][-1]["text"].startswith("[Plan mode]")
    assert len(blocks) == 2


def test_after_tool_results_it_is_one_user_message_with_the_step_note(tmp_path):
    ctx = _ctx(tmp_path, sub=True)
    ctx.max_iterations, ctx.iteration = 80, 5
    tail = [
        {"role": "user", "content": "look"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
        {"role": "tool", "content": "ok", "tool_call_id": "1"},
    ]
    out = with_plan_mode_note(with_step_note(tail, ctx), ctx)
    assert out[:3] == tail and len(out) == 4
    assert out[3]["content"].startswith("[Step 5 of 80]") and "[Plan mode]" in out[3]["content"]

    alone = with_plan_mode_note(tail, _ctx(tmp_path))
    assert alone[-1] == {"role": "user", "content": plan_mode_note(_ctx(tmp_path))}


def test_no_note_without_plan_mode(tmp_path):
    msgs = [{"role": "user", "content": "hi"}]
    assert with_plan_mode_note(msgs, _ctx(tmp_path, plan_mode=False)) is msgs


# ── exit_plan_mode ────────────────────────────────────────────────────────────────


def _answering(answer: str, shown: list[str] | None = None):
    async def callback(plan: str) -> str:
        if shown is not None:
            shown.append(plan)
        return answer

    return callback


async def test_approval_ends_plan_mode_and_says_so(tmp_path):
    shown: list[str] = []
    events = []
    ctx = _ctx(tmp_path, approver=_answering(APPROVE, shown))
    ctx.metadata["session_id"] = "s1"
    ctx.event_bus.subscribe(lambda event: events.append(event))

    result = await _run_tool(ctx, "exit_plan_mode", {"plan": "  1. Add the flag  "})

    assert shown == ["1. Add the flag"]
    assert ctx.plan_mode is False
    assert result.startswith("The user approved the plan. Plan mode is off")
    assert [(e.type, e.data) for e in events] == [
        (EventType.PLAN_MODE_CHANGED, {"plan_mode": False, "session_id": "s1"})
    ]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (REVISE, "keep planning"),
        ("Use the existing parser instead", "Their feedback:\nUse the existing parser instead"),
        ("", "hasn't answered yet"),
    ],
)
async def test_anything_but_approval_keeps_planning(tmp_path, answer, expected):
    ctx = _ctx(tmp_path, approver=_answering(answer))
    result = await _run_tool(ctx, "exit_plan_mode", {"plan": "the plan"})
    assert expected in result
    assert ctx.plan_mode is True


async def test_exit_plan_mode_without_anyone_to_ask_or_outside_plan_mode(tmp_path):
    lonely = _ctx(tmp_path)
    assert "Nobody can approve" in await _run_tool(lonely, "exit_plan_mode", {"plan": "p"})
    off = _ctx(tmp_path, plan_mode=False, approver=_approve)
    assert "no approval is needed" in await _run_tool(off, "exit_plan_mode", {"plan": "p"})


def test_only_a_chat_that_can_approve_gets_exit_plan_mode(tmp_path):
    assert can_ask_for_approval(_ctx(tmp_path, approver=_approve))
    assert not can_ask_for_approval(_ctx(tmp_path))
    assert not can_ask_for_approval(_ctx(tmp_path, plan_mode=False, approver=_approve))


# ── A whole run ───────────────────────────────────────────────────────────────────


def _tool_call_stream(name: str, arguments: dict, call_id: str):
    async def stream():
        call = SimpleNamespace(
            id=call_id, index=0, function=SimpleNamespace(name=name, arguments=json.dumps(arguments))
        )
        delta = SimpleNamespace(content=None, tool_calls=[call], reasoning_content=None)
        yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="tool_calls")], usage=None)

    return stream()


def _text_stream(text: str):
    async def stream():
        delta = SimpleNamespace(content=text, tool_calls=None, reasoning_content=None)
        yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")], usage=None)

    return stream()


async def test_a_run_plans_gets_approval_then_makes_the_change(monkeypatch, tmp_path):
    (tmp_path / "app.py").write_text("FLAG = False\n", encoding="utf-8")
    replies = iter(
        [
            _tool_call_stream("write", {"file_path": "app.py", "content": "FLAG = True\n"}, "c1"),
            _tool_call_stream("read", {"file_path": "app.py"}, "c2"),
            _tool_call_stream("exit_plan_mode", {"plan": "Set FLAG to True in app.py"}, "c3"),
            _tool_call_stream("write", {"file_path": "app.py", "content": "FLAG = True\n"}, "c4"),
            _text_stream("Done."),
        ]
    )
    requests: list[dict] = []

    async def fake_acompletion(**kwargs):
        requests.append(kwargs)
        return next(replies)

    async def fake_provider(provider_name=None):
        return SimpleNamespace(name="mock", provider_type="openai", api_key="k", base_url="", enabled=True)

    async def no_proxy(*args, **kwargs):
        return ""

    monkeypatch.setattr(loop, "_resolve_provider", fake_provider)
    monkeypatch.setattr(
        loop, "litellm", SimpleNamespace(acompletion=fake_acompletion, exceptions=loop.litellm.exceptions)
    )
    monkeypatch.setattr("bunnyagent.core.proxy.resolve_llm_proxy", no_proxy)
    ctx = _ctx(tmp_path, approver=_approve)
    ctx.model, ctx.max_iterations = "deepseek-chat", 10

    await loop.run_agent(ctx, "Turn the flag on")

    results = [m["content"] for m in ctx.messages if m.get("role") == "tool"]
    assert results[0].startswith("Error: plan mode is on")  # the write before approval
    assert results[2].startswith("The user approved the plan")
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "FLAG = True\n"

    def offers_exit(request: dict) -> bool:
        return "exit_plan_mode" in {t["function"]["name"] for t in request.get("tools") or []}

    def ends_with_note(request: dict) -> bool:
        last = request["messages"][-1]
        return last["role"] == "user" and "[Plan mode]" in str(last["content"])

    assert [offers_exit(r) for r in requests] == [True, True, True, False, False]
    assert [ends_with_note(r) for r in requests] == [True, True, True, False, False]
    assert not any("[Plan mode]" in str(m.get("content")) for m in ctx.messages)  # never stored


# ── Wiring ────────────────────────────────────────────────────────────────────────


def test_sub_agents_inherit_plan_mode():
    source = Path(__file__).resolve().parents[1] / "src" / "bunnyagent" / "core" / "agent" / "agents.py"
    assert 'sub_context.plan_mode = bool(getattr(parent_context, "plan_mode", False))' in source.read_text("utf-8")


def test_a_handover_keeps_the_chats_plan_mode():
    from bunnyagent.serve.api.prompt import PromptRequest, _handover_request

    request = PromptRequest(message="plan the cache", plan_mode=True)
    switched = {"agent": "engineer", "from": "general", "request": "Plan the cache layer"}
    assert _handover_request(request, switched, plan_mode=True).plan_mode is True
    assert _handover_request(request, switched, plan_mode=False).plan_mode is False
    assert PromptRequest(message="hi").plan_mode is False


@pytest.fixture
def no_request_store(monkeypatch):
    """request_user_input without the database or push notifications; records what it stores."""
    import bunnyagent.core.task.request_service as request_service

    stored: dict[str, list] = {"created": [], "decided": []}

    async def fake_create_request(db, **kwargs):
        stored["created"].append(kwargs)

    async def fake_decide_request(db, key, user_id, decision, **kwargs):
        stored["decided"].append((key, decision))
        return {}

    class _NoDb:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *exc):
            return False

    async def no_push(**kwargs):
        return None

    monkeypatch.setattr(request_service, "create_request", fake_create_request)
    monkeypatch.setattr(request_service, "decide_request", fake_decide_request)
    monkeypatch.setattr(request_service, "register_live_future", lambda key, future: None)
    monkeypatch.setattr("bunnyagent.core.database.async_session_factory", lambda: _NoDb())
    monkeypatch.setattr("bunnyagent.core.push.notify_request_created", no_push)
    return stored


async def test_the_plan_card_is_marked_and_comes_back_after_a_reload(no_request_store):
    from bunnyagent.serve.api import input as input_api

    events: list[AgentEvent] = []
    bus = EventBus()
    bus.subscribe(events.append)
    future = await input_api.request_user_input(
        bus, "s-plan", "## Plan\n1. Do it", options=[APPROVE, REVISE], kind="plan", title="Plan ready"
    )
    try:
        assert events[0].data["kind"] == "plan" and events[0].data["options"] == [APPROVE, REVISE]
        assert no_request_store["created"][0]["title"] == "Plan ready"
        pending = input_api.get_pending_for_session("s-plan")
        assert pending == [events[0].data]
    finally:
        input_api.pop_pending(events[0].data["input_id"])
        future.cancel()


async def test_a_chat_message_ends_the_wait_for_approval(no_request_store, tmp_path):
    from bunnyagent.core.agent.plan_mode import REPLIED_IN_CHAT
    from bunnyagent.serve.api import input as input_api

    events: list[AgentEvent] = []
    bus = EventBus()
    bus.subscribe(events.append)
    plan = await input_api.request_user_input(bus, "s-reply", "the plan", options=[APPROVE, REVISE], kind="plan")
    question = await input_api.request_user_input(bus, "s-reply", "Which database?")
    plan_key = events[0].data["input_id"]
    try:
        assert await input_api.end_pending_plan_approval(None, "s-reply", 1, bus)  # type: ignore[arg-type]

        assert plan.result() == REPLIED_IN_CHAT
        assert not question.done()  # an ordinary question still waits for its answer
        assert no_request_store["decided"] == [(plan_key, "cancel")]
        assert events[-1].type == EventType.REQUEST_RESOLVED and events[-1].data["request_key"] == plan_key
        assert [p["question"] for p in input_api.get_pending_for_session("s-reply")] == ["Which database?"]
        assert not await input_api.end_pending_plan_approval(None, "s-reply", 1, bus)  # type: ignore[arg-type]
    finally:
        input_api.pop_pending(events[1].data["input_id"])
        question.cancel()

    ctx = _ctx(tmp_path, approver=_answering(REPLIED_IN_CHAT))
    result = await _run_tool(ctx, "exit_plan_mode", {"plan": "the plan"})
    assert "chat message" in result and ctx.plan_mode is True


def test_the_terminal_switches_plan_mode_with_a_command(tmp_path):
    from bunnyagent.cli.tui import SLASH_COMMANDS
    from bunnyagent.core.agent.plan_mode import toggle_plan_mode

    ctx = _ctx(tmp_path, plan_mode=False)
    assert "/plan" in SLASH_COMMANDS
    assert toggle_plan_mode(ctx).startswith("Plan mode on") and ctx.plan_mode
    assert toggle_plan_mode(ctx, "on").startswith("Plan mode on") and ctx.plan_mode
    assert toggle_plan_mode(ctx).startswith("Plan mode off") and not ctx.plan_mode
    assert toggle_plan_mode(ctx, "off").startswith("Plan mode off") and not ctx.plan_mode
