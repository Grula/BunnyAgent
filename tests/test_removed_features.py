"""Features that were removed must stay removed, including their database tables."""

from __future__ import annotations

import importlib.util

import pytest


def test_the_meeting_feature_is_gone():
    from bunnyagent.core.agent.tools.registry import registry
    from bunnyagent.core.agent.tools.tool_search import GROUPS

    assert importlib.util.find_spec("bunnyagent.core.meeting") is None
    assert importlib.util.find_spec("bunnyagent.serve.api.meeting") is None
    assert registry.get("meeting_process") is None
    assert all("meeting_process" not in group.tools for group in GROUPS)


@pytest.mark.asyncio
async def test_init_db_drops_the_meeting_table(tmp_path, monkeypatch):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import bunnyagent.core.database as database

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'with-meetings.db'}")
    # A database from before the removal, with meetings saved in it.
    async with engine.begin() as conn:
        await conn.execute(
            text("CREATE TABLE meeting_sessions (id INTEGER PRIMARY KEY, session_id VARCHAR(32), notes TEXT)")
        )
        await conn.execute(text("CREATE INDEX ix_meeting_sessions_session_id ON meeting_sessions(session_id)"))
        await conn.execute(text("INSERT INTO meeting_sessions (session_id, notes) VALUES ('s1', '[]')"))

    monkeypatch.setattr(database, "engine", engine)
    # init_db also seeds rows: keep them in this test's database, not the shared one.
    monkeypatch.setattr(database, "async_session_factory", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(database, "_ensure_workspace_dirs", lambda: None)
    monkeypatch.setattr(database, "_migrate_db_to_home", lambda: None)
    await database.init_db()

    async with engine.begin() as conn:
        tables = [row[0] for row in (await conn.execute(text("SELECT name FROM sqlite_master"))).fetchall()]
    assert not [name for name in tables if "meeting" in name]
    assert "conversations" in tables
    await engine.dispose()


_BACKGROUND_TOOLS = (
    "delegate_background", "background_list", "background_status", "background_wait", "background_cancel",
    "background_group_start", "background_group_status", "background_group_wait", "background_group_cancel",
)


def test_the_background_delegation_feature_is_gone():
    import bunnyagent.core.agent.tools.agent  # noqa: F401  (registers the delegation tools)
    from bunnyagent.core.agent import agents
    from bunnyagent.core.agent.tools.registry import registry
    from bunnyagent.core.agent.tools.tool_search import GROUPS

    for module in ("background", "background_group", "background_outbox", "background_read", "semantic_summary"):
        assert importlib.util.find_spec(f"bunnyagent.core.agent.{module}") is None, module
    assert importlib.util.find_spec("bunnyagent.serve.api.background_tasks") is None
    for tool in _BACKGROUND_TOOLS:
        assert registry.get(tool) is None, tool
        assert all(tool not in group.tools for group in GROUPS), tool
    assert not any("delegate_background" in line for line in agents._TEAM_PROMPT_TOOL_LINES)


@pytest.mark.asyncio
async def test_init_db_drops_the_background_tables(tmp_path, monkeypatch):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import bunnyagent.core.database as database

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'with-background-jobs.db'}")
    # A database from before the removal, with a finished job saved in it.
    async with engine.begin() as conn:
        for table in database._REMOVED_BACKGROUND_TABLES:
            await conn.execute(text(f"CREATE TABLE {table} (id VARCHAR(32) PRIMARY KEY, status VARCHAR(20))"))
        await conn.execute(text("CREATE INDEX ix_background_delegations_status ON background_delegations(status)"))
        await conn.execute(text("INSERT INTO background_delegations VALUES ('j1', 'succeeded')"))

    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "async_session_factory", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(database, "_ensure_workspace_dirs", lambda: None)
    monkeypatch.setattr(database, "_migrate_db_to_home", lambda: None)
    await database.init_db()

    async with engine.begin() as conn:
        tables = [row[0] for row in (await conn.execute(text("SELECT name FROM sqlite_master"))).fetchall()]
    assert not [name for name in tables if name.startswith(("background_", "ix_background_"))]
    assert "conversations" in tables
    await engine.dispose()


@pytest.mark.asyncio
async def test_removed_tools_are_stripped_from_saved_agent_permissions(monkeypatch):
    import json

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import bunnyagent.core.database as database

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "async_session_factory", factory)
    kept = {"read": "auto", "browser": "deny", "mcp__github__create_issue": "confirm"}
    saved = {**kept, "delegate_background": "deny", "background_wait": "auto", "meeting_process": "deny"}
    async with factory() as session:
        for name, builtin in (("architect", True), ("my_custom_agent", False), ("__default__", True)):
            session.add(database.AgentProfile(user_id=1, name=name, display_name=name, role="r", goal="g",
                                              is_default=builtin, tool_permissions=json.dumps(saved)))
        session.add(database.AgentProfile(user_id=1, name="broken", display_name="b", role="r", goal="g",
                                          tool_permissions="not json"))
        await session.commit()

    await database._strip_removed_tool_permissions()

    async with factory() as session:
        rows = {p.name: p.tool_permissions for p in (await session.execute(select(database.AgentProfile))).scalars()}
    for name in ("architect", "my_custom_agent", "__default__"):
        assert json.loads(rows[name]) == kept, name
    assert rows["broken"] == "not json"  # unreadable: left as it was
    await engine.dispose()
