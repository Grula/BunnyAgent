"""Custom slash commands: prompts you keep as Markdown files and run as ``/name args``.

The format is Claude Code's custom commands: one ``.md`` file per command, the file name is
the command (``review.md`` → ``/review``; ``git/commit.md`` → ``/git:commit``), and an
optional front matter gives a ``description`` and an ``argument-hint`` for the menu::

    ---
    description: Review a file for bugs
    argument-hint: <file>
    ---
    Review $ARGUMENTS for correctness bugs. Report each with the line and a fix.

``$ARGUMENTS`` is everything after the command; ``$1`` ... ``$9`` are its words (quotes group
words). A body that uses neither gets the arguments appended.

Folders: ``~/.bunnyagent/commands/`` for every project and ``<workspace>/.bunnyagent/commands/``
for one; a project command wins over yours of the same name.

:func:`expand_message` turns ``/name args`` into the prompt the agent gets, starting with the
line ``[Command] /name args`` so the chat can show what the user typed
(``frontend/src/lib/messageTransforms.ts``). The web chat's own commands (``/model``,
``/compact``, ...) never reach the server, and a ``/word`` that is no command is an ordinary message.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

from bunnyagent.core.paths import data_dir, workspace_data_dir

logger = logging.getLogger(__name__)

COMMANDS_DIR = "commands"
COMMAND_PREFIX = "[Command] "
_INVOCATION = re.compile(r"/([A-Za-z0-9][\w:.-]*)(?:\s+(.*))?", re.DOTALL)
_MAX_COMMAND_BYTES = 100_000


@dataclass(frozen=True)
class CustomCommand:
    name: str
    description: str
    argument_hint: str
    body: str
    source: str  # "user" or "project"
    path: str


def user_commands_dir() -> Path:
    return data_dir(create=False) / COMMANDS_DIR


def project_commands_dir(workspace: str | os.PathLike[str]) -> Path:
    return workspace_data_dir(workspace) / COMMANDS_DIR


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """``key: value`` lines between ``---`` fences at the top, and the rest of the file."""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            meta: dict[str, str] = {}
            for line in lines[1:end]:
                key, sep, value = line.partition(":")
                if sep and key.strip():
                    meta[key.strip().lower()] = value.strip().strip("\"'")
            return meta, "\n".join(lines[end + 1 :]).lstrip("\n")
    return {}, text


def _first_line(body: str) -> str:
    for line in body.splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line if len(line) <= 100 else line[:97] + "..."
    return ""


def _read_dir(folder: Path, source: str) -> dict[str, CustomCommand]:
    found: dict[str, CustomCommand] = {}
    if not folder.is_dir():
        return found
    for path in sorted(folder.rglob("*.md")):
        relative = path.relative_to(folder).with_suffix("")
        name = ":".join(relative.parts)
        if not _INVOCATION.fullmatch(f"/{name}"):
            continue
        try:
            if path.stat().st_size > _MAX_COMMAND_BYTES:
                logger.warning("Command file %s is too large; skipped", path)
                continue
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        meta, body = parse_front_matter(text)
        found[name] = CustomCommand(
            name=name,
            description=meta.get("description") or _first_line(body),
            argument_hint=meta.get("argument-hint", ""),
            body=body,
            source=source,
            path=str(path),
        )
    return found


def load_commands(workspace: str | os.PathLike[str] | None) -> dict[str, CustomCommand]:
    """Every custom command in ``workspace``, by name; the project's win over the user's."""
    commands = _read_dir(user_commands_dir(), "user")
    if workspace:
        commands.update(_read_dir(project_commands_dir(workspace), "project"))
    return commands


def parse_invocation(message: str) -> tuple[str, str] | None:
    """``("name", "args")`` for a message that is ``/name args``, else None (``/etc/hosts`` is not)."""
    match = _INVOCATION.fullmatch((message or "").strip())
    if not match:
        return None
    return match.group(1), (match.group(2) or "").strip()


def expand(command: CustomCommand, arguments: str) -> str:
    """The command's prompt with its arguments filled in."""
    try:
        words = shlex.split(arguments)
    except ValueError:  # an unclosed quote
        words = arguments.split()
    body = command.body
    uses_arguments = "$ARGUMENTS" in body or re.search(r"\$[1-9]", body) is not None
    body = re.sub(r"\$([1-9])", lambda m: words[int(m.group(1)) - 1] if int(m.group(1)) <= len(words) else "", body)
    body = body.replace("$ARGUMENTS", arguments)
    if arguments and not uses_arguments:
        body = f"{body.rstrip()}\n\nARGUMENTS: {arguments}"
    return body.strip()


def expand_message(message: str, workspace: str | os.PathLike[str] | None) -> str | None:
    """The prompt for a ``/name args`` message naming a custom command, or None."""
    invocation = parse_invocation(message)
    if invocation is None:
        return None
    name, arguments = invocation
    command = load_commands(workspace).get(name)
    if command is None:
        return None
    typed = f"/{name} {arguments}".rstrip()
    return f"{COMMAND_PREFIX}{typed}\n\n{expand(command, arguments)}"


def describe_commands(workspace: str | os.PathLike[str] | None) -> str:
    """The custom commands as text, for ``/commands`` in the terminal UIs."""
    commands = load_commands(workspace)
    lines = [f"Your commands: {user_commands_dir()}"]
    if workspace:
        lines.append(f"Project commands: {project_commands_dir(workspace)}")
    if not commands:
        lines.append("No custom commands yet: add a Markdown file there (review.md is /review).")
    for command in commands.values():
        hint = f" {command.argument_hint}" if command.argument_hint else ""
        lines.append(f"/{command.name}{hint}  {command.description} ({command.source})")
    return "\n".join(lines)
