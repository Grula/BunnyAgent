"""Custom slash commands: Markdown prompts run as /name args (core/agent/commands.py)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from bunnyagent.core.agent import commands
from bunnyagent.core.agent.commands import (
    COMMAND_PREFIX,
    describe_commands,
    expand,
    expand_message,
    load_commands,
    parse_front_matter,
    parse_invocation,
)
from bunnyagent.core.agent.middlewares.title_middleware import title_source_text


@pytest.fixture
def user_dir(monkeypatch, tmp_path) -> Path:
    folder = tmp_path / "home" / ".bunnyagent" / "commands"
    monkeypatch.setattr(commands, "user_commands_dir", lambda: folder)
    return folder


@pytest.fixture
def workspace(tmp_path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    return folder


def _command(folder: Path, name: str, text: str) -> None:
    path = folder / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_front_matter_gives_the_menu_text():
    meta, body = parse_front_matter('---\ndescription: "Review a file"\nargument-hint: <file>\n---\n\nReview $1.\n')
    assert meta == {"description": "Review a file", "argument-hint": "<file>"}
    assert body == "Review $1."
    assert parse_front_matter("No front matter") == ({}, "No front matter")
    assert parse_front_matter("---\nunclosed") == ({}, "---\nunclosed")


def test_only_a_leading_command_name_is_a_command():
    assert parse_invocation("/review src/app.py") == ("review", "src/app.py")
    assert parse_invocation("  /git:commit  ") == ("git:commit", "")
    assert parse_invocation("/fix\nthe login\nbug") == ("fix", "the login\nbug")
    for text in ("/etc/hosts is broken", "review /x", "/", "/ review", "//x"):
        assert parse_invocation(text) is None


def test_commands_come_from_both_folders_and_the_project_wins(user_dir, workspace):
    _command(user_dir, "review", "---\ndescription: Mine\n---\nReview it.")
    _command(user_dir, "git/commit", "# Commit the staged changes\n\nWrite a message.")
    _command(workspace / ".bunnyagent" / "commands", "review", "Project review.")
    found = load_commands(workspace)
    assert sorted(found) == ["git:commit", "review"]
    assert (found["review"].source, found["review"].body) == ("project", "Project review.")
    assert found["git:commit"].description == "Commit the staged changes"  # from the first line
    assert sorted(load_commands(None)) == ["git:commit", "review"]  # no project: yours only
    assert load_commands(None)["review"].description == "Mine"


def test_arguments_fill_the_prompt():
    cmd = commands.CustomCommand("c", "", "", "Compare $1 with $2. All: $ARGUMENTS. Missing: [$3]", "user", "")
    assert expand(cmd, '"a b" c') == 'Compare a b with c. All: "a b" c. Missing: []'
    plain = commands.CustomCommand("p", "", "", "Explain this code.", "user", "")
    assert expand(plain, "src/x.py") == "Explain this code.\n\nARGUMENTS: src/x.py"
    assert expand(plain, "") == "Explain this code."
    assert expand(cmd, "'unclosed") == "Compare 'unclosed with . All: 'unclosed. Missing: []"


def test_a_message_becomes_the_prompt_with_what_was_typed_first(user_dir, workspace):
    _command(user_dir, "review", "Review $ARGUMENTS for bugs.")
    assert expand_message("/review src/app.py", workspace) == (
        f"{COMMAND_PREFIX}/review src/app.py\n\nReview src/app.py for bugs."
    )
    assert expand_message("/unknown thing", workspace) is None
    assert expand_message("just text", workspace) is None


def test_the_title_comes_from_the_prompt_not_the_marker(user_dir, workspace):
    _command(user_dir, "review", "Review $ARGUMENTS for bugs.")
    message = expand_message("/review src/app.py", workspace)
    assert message is not None
    assert title_source_text(message) == "Review src/app.py for bugs."


def test_describe_lists_them_for_the_terminal(user_dir, workspace):
    assert "No custom commands yet" in describe_commands(workspace)
    _command(user_dir, "review", "---\ndescription: Review a file\nargument-hint: <file>\n---\nReview $1.")
    assert "/review <file>  Review a file (user)" in describe_commands(workspace)


async def test_the_prompt_endpoint_sends_the_expanded_prompt(monkeypatch, user_dir, workspace):
    from bunnyagent.serve.api import prompt as prompt_api

    _command(user_dir, "review", "Review $ARGUMENTS for bugs.")
    conv = SimpleNamespace(id=1, workspace=str(workspace))
    assert prompt_api._expand_custom_command("/review a.py", conv) == (
        f"{COMMAND_PREFIX}/review a.py\n\nReview a.py for bugs."
    )
    assert prompt_api._expand_custom_command("/etc/hosts", conv) is None

    # A follow-up sent while the agent works is queued as the expanded prompt too.
    from bunnyagent.core.agent.context import AgentContext

    async def owned(*args):
        return conv

    context = AgentContext(workspace=workspace)
    context.metadata["_accept_followups"] = True
    monkeypatch.setattr(prompt_api, "get_owned_conversation", owned)
    monkeypatch.setattr(prompt_api, "_tasks", {"s": SimpleNamespace(done=lambda: False)})
    monkeypatch.setattr(prompt_api, "_contexts", {"s": context})
    await prompt_api.prompt_async("s", prompt_api.PromptRequest(message="/review b.py"), None, None, None)  # type: ignore[arg-type]
    assert context.metadata["_pending_user_messages"] == [f"{COMMAND_PREFIX}/review b.py\n\nReview b.py for bugs."]


async def test_the_api_lists_the_chats_commands(monkeypatch, user_dir, workspace):
    from bunnyagent.serve.api import commands as api

    _command(user_dir, "review", "---\ndescription: Review\nargument-hint: <file>\n---\nReview $1.")
    _command(workspace / ".bunnyagent" / "commands", "deploy", "Deploy it.")

    async def owned(db, session_id, user):
        return SimpleNamespace(workspace=str(workspace))

    monkeypatch.setattr(api, "get_owned_conversation", owned)
    listed = await api.list_commands("s", SimpleNamespace(id=1), None)  # type: ignore[arg-type]
    assert [(c.name, c.argument_hint, c.source) for c in listed] == [
        ("deploy", "", "project"),
        ("review", "<file>", "user"),
    ]
    assert [c.name for c in await api.list_commands(None, SimpleNamespace(id=1), None)] == ["review"]  # type: ignore[arg-type]
