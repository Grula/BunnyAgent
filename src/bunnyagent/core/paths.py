"""Where BunnyAgent keeps its data, and the CrabAgent names it still honours.

BunnyAgent was called CrabAgent. Data written under the old names keeps working without
being moved: ``~/.crabagent`` (with its ``crabagent.db``) is used while ``~/.bunnyagent``
does not exist, and a project's ``.crabagent/`` folder while it has no ``.bunnyagent/``.
Moving them to the new names is safe at any time: the new name wins when both exist.
``CRAB_*`` settings are read as ``BUNNY_*`` when only the old name is set.

No heavy imports here: ``core/config.py`` imports this before anything else.
"""

from __future__ import annotations

import os
from collections.abc import MutableMapping
from pathlib import Path

DATA_DIR_NAME = ".bunnyagent"
LEGACY_DATA_DIR_NAME = ".crabagent"
# Both names, for lists of folders to skip or protect inside a project.
DATA_DIR_NAMES = (DATA_DIR_NAME, LEGACY_DATA_DIR_NAME)
DB_FILE_NAME = "bunnyagent.db"
LEGACY_DB_FILE_NAME = "crabagent.db"
ENV_PREFIX = "BUNNY_"
LEGACY_ENV_PREFIX = "CRAB_"


def _data_folder_in(base: Path) -> Path:
    new, old = base / DATA_DIR_NAME, base / LEGACY_DATA_DIR_NAME
    return old if not new.exists() and old.is_dir() else new


def data_dir(create: bool = True) -> Path:
    """The user's data folder: ``~/.bunnyagent``, or ``~/.crabagent`` from before the rename."""
    folder = _data_folder_in(Path.home())
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def database_path() -> Path:
    """The main database: ``bunnyagent.db`` in the data folder, or the old ``crabagent.db``."""
    folder = data_dir()
    new, old = folder / DB_FILE_NAME, folder / LEGACY_DB_FILE_NAME
    return old if not new.exists() and old.exists() else new


def workspace_data_dir(workspace: str | os.PathLike[str]) -> Path:
    """A project's own folder (snapshots, project tools and skills): ``<workspace>/.bunnyagent``,
    or its ``.crabagent`` from before the rename. Not created here."""
    return _data_folder_in(Path(workspace))


def _dotenv_values(dotenv: Path) -> dict[str, str]:
    try:
        lines = dotenv.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in lines:
        name, sep, value = line.strip().partition("=")
        if sep and name and not name.startswith("#"):
            values[name.strip()] = value.strip().strip("\"'")
    return values


def adopt_legacy_environment(env: MutableMapping[str, str] | None = None, dotenv: Path = Path(".env")) -> None:
    """Read ``CRAB_*`` settings (environment and ``.env``) as ``BUNNY_*`` where only the old name is set."""
    env = os.environ if env is None else env
    file_values = _dotenv_values(dotenv)
    sources = [dict(env), file_values]  # the environment beats .env, as in pydantic-settings
    for source in sources:
        for key, value in source.items():
            if not key.startswith(LEGACY_ENV_PREFIX):
                continue
            new_key = ENV_PREFIX + key[len(LEGACY_ENV_PREFIX) :]
            if new_key not in env and new_key not in file_values:
                env[new_key] = value
