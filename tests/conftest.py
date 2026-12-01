import asyncio
import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest

# Tests must never touch the user's real database (~/.bunnyagent/bunnyagent.db).
# Point BunnyAgent at a throwaway one before anything imports bunnyagent: its
# engine is created at import time from BUNNY_DB_URL.
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="bunnyagent-tests-"))
os.environ.setdefault("BUNNY_DB_URL", f"sqlite+aiosqlite:///{_TEST_DB_DIR / 'bunnyagent.db'}")
atexit.register(shutil.rmtree, _TEST_DB_DIR, True)  # one folder per test run; don't leave it in /tmp


def _create_test_tables() -> None:
    from bunnyagent.core import database

    async def create():
        async with database.engine.begin() as conn:
            await conn.run_sync(database.Base.metadata.create_all)
        await database.engine.dispose()  # don't carry pooled connections across event loops

    asyncio.run(create())


_create_test_tables()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _no_context_window_lookup(request, monkeypatch):
    """Agent runs ask the provider's server for its context window (context_window.py).

    Test providers point at made-up or real hosts, so the lookup is stubbed out
    for every test; mark a test ``context_window_lookup`` to keep the real one.
    """
    if request.node.get_closest_marker("context_window_lookup"):
        return

    async def _none(*args, **kwargs):
        return None, ""

    monkeypatch.setattr("bunnyagent.core.agent.context_window.discover_context_window", _none)
