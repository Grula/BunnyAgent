"""Data locations after the rename from CrabAgent: new names first, the old ones still honoured."""

from __future__ import annotations

from pathlib import Path

import pytest

from bunnyagent.core import paths


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))  # Path.home() honours $HOME
    return tmp_path


def test_a_fresh_install_uses_the_new_names(home):
    assert paths.data_dir() == home / ".bunnyagent"
    assert (home / ".bunnyagent").is_dir()
    assert paths.database_path() == home / ".bunnyagent" / "bunnyagent.db"


def test_data_from_before_the_rename_is_used_where_it_is(home):
    (home / ".crabagent").mkdir()
    (home / ".crabagent" / "crabagent.db").write_bytes(b"")

    assert paths.data_dir() == home / ".crabagent"
    assert paths.database_path() == home / ".crabagent" / "crabagent.db"
    assert not (home / ".bunnyagent").exists()  # nothing is created or moved


def test_the_new_names_win_once_they_exist(home):
    (home / ".crabagent").mkdir()
    (home / ".bunnyagent").mkdir()
    (home / ".bunnyagent" / "crabagent.db").write_bytes(b"")  # a moved folder with its old database
    assert paths.data_dir() == home / ".bunnyagent"
    assert paths.database_path() == home / ".bunnyagent" / "crabagent.db"
    (home / ".bunnyagent" / "bunnyagent.db").write_bytes(b"")
    assert paths.database_path() == home / ".bunnyagent" / "bunnyagent.db"


def test_a_projects_own_folder(tmp_path):
    assert paths.workspace_data_dir(tmp_path) == tmp_path / ".bunnyagent"
    (tmp_path / ".crabagent").mkdir()
    assert paths.workspace_data_dir(tmp_path) == tmp_path / ".crabagent"
    (tmp_path / ".bunnyagent").mkdir()
    assert paths.workspace_data_dir(tmp_path) == tmp_path / ".bunnyagent"


def test_old_settings_count_where_only_the_old_name_is_set(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        'CRAB_SERVE_PORT="6000"\nBUNNY_WEB_PROXY=new\nCRAB_WEB_PROXY=old\n# CRAB_X=no\n', encoding="utf-8"
    )
    env = {"CRAB_JWT_SECRET": "s3cret", "CRAB_DB_URL": "old", "BUNNY_DB_URL": "new"}

    paths.adopt_legacy_environment(env, dotenv)

    assert env["BUNNY_JWT_SECRET"] == "s3cret"  # environment, old name only
    assert env["BUNNY_DB_URL"] == "new"  # the new name always wins
    assert env["BUNNY_SERVE_PORT"] == "6000"  # .env, old name only
    assert "BUNNY_WEB_PROXY" not in env  # .env has the new name: pydantic reads it from there
    assert "BUNNY_X" not in env  # comments are not settings
