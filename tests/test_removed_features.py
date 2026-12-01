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
