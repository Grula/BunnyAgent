"""Reference projects: other folders a chat may read but never change.

A chat can attach up to :data:`MAX_REFERENCES` project folders
(``Conversation.reference_paths``, a JSON list). Agents study them with ``read``,
``grep``, ``glob`` and ``code_search(project=...)`` and apply what they learn to the
chat's own workspace. ``ToolRegistry.execute`` asks :func:`write_refusal` before a
tool runs, so a change to a reference is refused before the user is asked to
approve it or a molt snapshot is taken.

This is a guard against mistakes, not a sandbox: a shell command can still reach a
reference through a path it builds at run time, and a reference repository's own git
configuration is trusted.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path
from typing import Any

MAX_REFERENCES = 5
SECTION_HEADING = "## Reference projects (read-only)"

# ── Read-only shell commands ──────────────────────────────────────────────────────────
# A shell command may touch a reference only when every part of it is one of these
# programs, called without an option that writes a file or runs another command.
# Running the project's own code (python, npm, make, pytest) is left out on purpose:
# it writes caches into it.
_READ_ONLY_PROGRAMS = frozenset(
    {
        "ls",
        "find",
        "cat",
        "head",
        "tail",
        "wc",
        "grep",
        "egrep",
        "fgrep",
        "rg",
        "tree",
        "file",
        "stat",
        "du",
        "sort",
        "uniq",
        "cut",
        "nl",
        "diff",
        "cmp",
        "md5sum",
        "sha256sum",
        "cd",
        "pwd",
        "echo",
        "basename",
        "dirname",
        "realpath",
        "readlink",
    }
)
_READ_ONLY_GIT = frozenset(
    {
        "log",
        "show",
        "diff",
        "status",
        "blame",
        "ls-files",
        "ls-tree",
        "grep",
        "rev-parse",
        "describe",
        "shortlog",
        "cat-file",
    }
)
# git options before the subcommand that are allowed; any other (-c above all, which can
# name a command to run) makes the command not read-only.
_GIT_GLOBAL_WITH_VALUE = frozenset({"-C", "--git-dir", "--work-tree"})
_GIT_GLOBAL_FLAGS = frozenset({"--no-pager", "-P", "--no-optional-locks", "--literal-pathspecs"})
_UNSAFE_FIND_ACTIONS = frozenset(
    {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls"}
)
_COMMAND_OPERATORS = frozenset({"|", "||", "&", "&&", ";"})
_WRITING_REDIRECTS = frozenset({">", ">>", "&>", "&>>", ">|"})
_SHELL_PUNCTUATION = frozenset("();<>|&")
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _shell_tokens(command: str) -> list[str] | None:
    """Words and operators of a shell command, quotes respected; None when it doesn't parse."""
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return None


def _short_flags(args: list[str]) -> str:
    """The letters of every short-option cluster: ``-uo`` and ``-n`` give ``"uon"``."""
    return "".join(arg[1:] for arg in args if arg.startswith("-") and not arg.startswith("--"))


def _git_is_read_only(args: list[str]) -> bool:
    index = 0
    while index < len(args) and args[index].startswith("-"):
        arg = args[index]
        if arg in _GIT_GLOBAL_WITH_VALUE:
            index += 2
        elif arg in _GIT_GLOBAL_FLAGS or arg.startswith(("--git-dir=", "--work-tree=")):
            index += 1
        else:
            return False
    if index >= len(args) or args[index] not in _READ_ONLY_GIT:
        return False
    rest = args[index + 1 :]
    return not any(arg.startswith(("--output", "--open-files-in-pager", "-O")) or arg == "--ext-diff" for arg in rest)


def _program_is_read_only(words: list[str]) -> bool:
    if _ENV_ASSIGNMENT.match(words[0]):
        return False  # VAR=... prefixes can change what a program runs (GIT_EXTERNAL_DIFF)
    program, args = Path(words[0]).name, words[1:]
    if program == "git":
        return _git_is_read_only(args)
    if program not in _READ_ONLY_PROGRAMS:
        return False
    if program == "find":
        return not _UNSAFE_FIND_ACTIONS.intersection(args)
    if program == "sort":  # -o FILE writes the output, -T DIR its temporary files
        return not ({"o", "T"} & set(_short_flags(args))) and not any(
            arg.startswith(("--output", "--temporary-directory")) for arg in args
        )
    if program == "tree":  # -o FILE writes the listing to a file
        return "o" not in _short_flags(args) and not any(arg.startswith("--output") for arg in args)
    if program == "uniq":  # a second file argument is the output file
        return len([arg for arg in args if not arg.startswith("-")]) <= 1
    if program == "rg":  # --pre CMD runs CMD on every file
        return not any(arg.startswith("--pre") for arg in args)
    if program == "file":  # -C compiles a magic file next to it
        return not any(arg in ("-C", "--compile") for arg in args)
    return True


def is_read_only_command(command: str) -> bool:
    """Whether a shell command can only read: known read-only programs without writing options,
    no redirect except to /dev/null, no command substitution, subshell or heredoc. Unsure means no."""
    if "`" in command or "$(" in command:
        return False
    tokens = _shell_tokens(command)
    if tokens is None:
        return False
    words: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        nxt = tokens[index + 1] if index + 1 < len(tokens) else ""
        if token in _COMMAND_OPERATORS:
            if words and not _program_is_read_only(words):
                return False
            words = []
        elif token in _WRITING_REDIRECTS or token == ">&":
            harmless = nxt == "/dev/null" if token != ">&" else nxt.isdigit()
            if not harmless:
                return False
            if words and words[-1].isdigit():
                words.pop()  # the file descriptor in 2>/dev/null
            index += 1
        elif token == "<":
            index += 1  # reading a file in is fine
        elif set(token) <= _SHELL_PUNCTUATION:
            return False  # (, ), <<, <(, |& ...: subshells, heredocs, process substitution
        else:
            words.append(token)
        index += 1
    return not words or _program_is_read_only(words)


# ── Tools that change files ───────────────────────────────────────────────────────────
# Tools that create or change files, and the arguments that hold the target path.
_WRITE_PATH_ARGS: dict[str, tuple[str, ...]] = {
    "write": ("file_path",),
    "edit": ("file_path",),
    "office_create": ("file_path",),
    "office_edit": ("file_path",),
    "office_batch_edit": ("file_path",),
    "spreadsheet_export": ("output_path",),
}
# Tools that run commands, and the argument naming the folder they run in.
_COMMAND_DIR_ARGS: dict[str, str] = {"bash": "workdir", "run_tests": "workdir"}
# Where a path written in a shell command ends.
_PATH_END = r"(?=$|[\s/'\";|&()<>`])"


def parse_reference_paths(raw: str | None) -> list[str]:
    """The list stored on a conversation (JSON text); [] for anything unreadable."""
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(item) for item in value if isinstance(item, str) and item] if isinstance(value, list) else []


def dump_reference_paths(paths: list[str]) -> str:
    return json.dumps(paths) if paths else ""


def _contains(folder: Path, path: Path) -> bool:
    return path == folder or folder in path.parents


def validate_reference_paths(paths: list[str], workspace: str) -> list[str]:
    """Normalised, de-duplicated absolute folder paths; ValueError naming the first problem.

    ``workspace`` is the chat's; an empty one means the server's working folder, which is
    where such a chat runs (serve/api/prompt.py).
    """
    root = Path(workspace or os.getcwd()).expanduser().resolve()
    result: list[str] = []
    for raw in paths:
        text = (raw or "").strip()
        if not text:
            continue
        candidate = Path(text).expanduser()
        if not candidate.is_absolute():
            raise ValueError(f"'{text}' is not an absolute path")
        resolved = candidate.resolve()
        if not resolved.is_dir():
            raise ValueError(f"'{text}' is not an existing folder")
        if _contains(resolved, root):
            raise ValueError(f"'{text}' is the workspace or contains it; a reference must be another project")
        if _contains(root, resolved):
            raise ValueError(f"'{text}' is inside the workspace; a reference must be another project")
        if str(resolved) not in result:
            result.append(str(resolved))
    if len(result) > MAX_REFERENCES:
        raise ValueError(f"at most {MAX_REFERENCES} reference projects per chat")
    return result


def references_of(context: Any) -> list[Path]:
    metadata = getattr(context, "metadata", None) or {}
    return [Path(p) for p in metadata.get("reference_paths") or []]


def _workspace_of(context: Any) -> Path | None:
    workspace = getattr(context, "workspace", None)
    return Path(workspace).expanduser().resolve() if workspace else None


def _resolve(value: Any, base: Path | None) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value.strip()).expanduser()
    if not path.is_absolute():
        if base is None:
            return None
        path = base / path
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return None


def reference_containing(path: Path, context: Any) -> Path | None:
    """The chat's reference project that holds ``path`` (resolved), if any."""
    for reference in references_of(context):
        if _contains(reference, path):
            return reference
    return None


def _mentions(command: str, reference: Path, workspace: Path | None) -> bool:
    """Whether a shell command names the reference: absolute, ~/..., or relative to the workspace.

    A name only counts when the path ends there: a workspace ``app-v2`` next to a
    reference ``app`` is not the reference.
    """
    forms = {str(reference)}
    home = str(Path.home())
    if str(reference).startswith(home + os.sep):
        forms.add("~" + str(reference)[len(home) :])
    if workspace is not None:
        relative = os.path.relpath(reference, workspace)
        if relative.startswith(".."):
            forms.add(relative)
    return any(re.search(re.escape(form) + _PATH_END, command) for form in forms)


def write_refusal(tool_name: str, arguments: dict[str, Any], context: Any) -> str | None:
    """The error for a call that would change a reference project, or None when it may run."""
    references = references_of(context)
    if not references:
        return None
    workspace = _workspace_of(context)
    hint = "Reference projects are read-only: read them with read, grep, glob or code_search(project=...)."

    for key in _WRITE_PATH_ARGS.get(tool_name, ()):
        target = _resolve(arguments.get(key), workspace)
        reference = reference_containing(target, context) if target else None
        if reference:
            return f"Error: {target} is in the reference project {reference}. {hint} Make changes in the workspace."

    if tool_name not in _COMMAND_DIR_ARGS:
        return None
    command = arguments.get("command")
    read_only = tool_name == "bash" and isinstance(command, str) and is_read_only_command(command)
    shell_hint = (
        "Only read-only commands may touch them (ls, find, cat, head, grep, git log/show/diff, ...; "
        "no redirects, no -exec, nothing that runs their code or their tests)."
    )
    folder = _resolve(arguments.get(_COMMAND_DIR_ARGS[tool_name]), workspace)
    reference = reference_containing(folder, context) if folder else None
    if reference and not read_only:
        return f"Error: {tool_name} can't run this inside the reference project {reference}. {shell_hint} {hint}"

    if tool_name == "run_tests":
        # Test targets run the reference's own code, wherever the runner starts.
        for part in str(arguments.get("target") or "").split():
            target = _resolve(part.split("::", 1)[0], folder or workspace)
            reference = reference_containing(target, context) if target else None
            if reference:
                return f"Error: run_tests can't run tests of the reference project {reference}. {shell_hint} {hint}"

    if isinstance(command, str) and not read_only:
        for reference in references:
            if _mentions(command, reference, workspace):
                return f"Error: this command could change the reference project {reference}. {shell_hint} {hint}"
    return None


def resolve_project_root(project: str | None, context: Any) -> tuple[Path | None, str | None]:
    """``code_search``'s root: the workspace, or one of the chat's reference projects."""
    workspace = _workspace_of(context)
    if not project or not project.strip():
        return workspace, None
    wanted = _resolve(project, workspace)
    if wanted is not None and workspace is not None and wanted == workspace:
        return workspace, None
    for reference in references_of(context):
        if wanted == reference:
            return reference, None
    attached = ", ".join(str(r) for r in references_of(context)) or "none"
    return None, f"Error: '{project}' is not a reference project of this chat (attached: {attached})."


def prompt_section(context: Any) -> str:
    """The system prompt section listing the chat's reference projects, or ""."""
    references = references_of(context)
    if not references:
        return ""
    listed = "\n".join(f"- {reference}" for reference in references)
    return (
        f"{SECTION_HEADING}\n\n"
        "The user attached these projects so you can learn from them for the work in this workspace:\n"
        f"{listed}\n\n"
        '- Read them with read, grep and glob (absolute paths) and code_search(project="<path>"); '
        "in the shell only read-only commands (ls, find, cat, git log/show/diff). Never change them: "
        "writes, edits and commands that could change them, run their code or their tests are refused.\n"
        "- When the task builds on them, study them before changing anything here. Ask concrete "
        "questions (how one of them does X, in which files) instead of reading everything; if you can "
        "delegate, give each project to a scout in parallel with those questions.\n"
        "- Apply what you learn in this workspace, following their patterns where the task asks for it, "
        "and say in your report which reference informed what (with file:line)."
    )
