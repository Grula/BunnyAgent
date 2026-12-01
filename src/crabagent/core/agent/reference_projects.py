"""Reference projects: other folders a chat may read but never change.

A chat can attach up to :data:`MAX_REFERENCES` project folders
(``Conversation.reference_paths``, a JSON list). Agents study them with ``read``,
``grep``, ``glob`` and ``code_search(project=...)`` and apply what they learn to the
chat's own workspace. ``ToolRegistry.execute`` asks :func:`write_refusal` before a
tool runs, so a change to a reference is refused before the user is asked to
approve it or a molt snapshot is taken.

This is a guard against mistakes, not a sandbox: a shell command can still reach a
reference through a path it builds at run time.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

MAX_REFERENCES = 5
SECTION_HEADING = "## Reference projects (read-only)"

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
    """Normalised, de-duplicated absolute folder paths; ValueError naming the first problem."""
    root = Path(workspace).expanduser().resolve() if workspace else None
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
        if root is not None and _contains(resolved, root):
            raise ValueError(f"'{text}' is the workspace or contains it; a reference must be another project")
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


def _resolve(value: Any, workspace: Path | None) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value.strip()).expanduser()
    if not path.is_absolute():
        if workspace is None:
            return None
        path = workspace / path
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
    """Whether a shell command names the reference: absolute, ~/..., or relative to the workspace."""
    forms = {str(reference)}
    home = str(Path.home())
    if str(reference).startswith(home + os.sep):
        forms.add("~" + str(reference)[len(home) :])
    if workspace is not None:
        relative = os.path.relpath(reference, workspace)
        if relative.startswith(".."):
            forms.add(relative)
    return any(form in command for form in forms)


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

    if tool_name in _COMMAND_DIR_ARGS:
        folder = _resolve(arguments.get(_COMMAND_DIR_ARGS[tool_name]), workspace)
        reference = reference_containing(folder, context) if folder else None
        if reference:
            return f"Error: {tool_name} can't run inside the reference project {reference}. {hint}"
        command = arguments.get("command")
        if tool_name == "bash" and isinstance(command, str):
            for reference in references:
                if _mentions(command, reference, workspace):
                    return (
                        f"Error: this command touches the reference project {reference}, and bash is not "
                        f"used on reference projects. {hint}"
                    )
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
        '- Read them with read, grep and glob (absolute paths) and code_search(project="<path>"). '
        "Never change them: writes, edits and shell commands that touch them are refused.\n"
        "- When the task builds on them, study them before changing anything here. Ask concrete "
        "questions (how one of them does X, in which files) instead of reading everything; if you can "
        "delegate, give each project to a scout in parallel with those questions.\n"
        "- Apply what you learn in this workspace, following their patterns where the task asks for it, "
        "and say in your report which reference informed what (with file:line)."
    )
