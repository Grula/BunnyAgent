"""Hooks: your own shell commands that run at fixed points of an agent run.

The format is Claude Code's ``hooks`` setting, so a block written for it can be pasted in
(tool names differ: BunnyAgent's are lowercase, ``edit``, ``write``, ``bash``)::

    {
      "hooks": {
        "PostToolUse": [
          {"matcher": "edit|write",
           "hooks": [{"type": "command", "command": "ruff format \\"$(jq -r .tool_input.file_path)\\"",
                      "timeout": 30}]}
        ]
      }
    }

Files: ``~/.bunnyagent/hooks.json`` for every project, and ``<workspace>/.bunnyagent/hooks.json``
for one project (trusted like that folder's ``tools/``, which also run code). Both apply,
user hooks first. The top-level object may also be the event map itself.

Events (:data:`EVENTS`):

- ``PreToolUse``: before a tool runs (after the plan-mode and reference-project guards).
  It can block the call or decide its permission.
- ``PostToolUse``: after a tool ran. It can tell the agent something (lint output, a reminder).
- ``UserPromptSubmit``: before the main agent sees the user's message. It can add context
  for the agent or stop the run.
- ``Stop`` / ``SubagentStop``: when the main agent or a helper is about to finish. Blocking
  makes it go on, with the reason as its next instruction (at most
  :data:`MAX_STOP_CONTINUATIONS` times per run).

``matcher`` (tool events only): a regular expression matched against the whole tool name,
ignoring case (``edit|write``, ``bash``, ``mcp_.*``); empty or ``*`` matches every tool.

A hook reads a JSON object on stdin: ``session_id``, ``cwd``, ``hook_event_name``, ``agent``,
plus ``tool_name``/``tool_input`` (and ``tool_response`` after the call), ``prompt``, or
``last_assistant_message``/``stop_hook_active``. It runs in the workspace with
``BUNNY_PROJECT_DIR`` (and ``CLAUDE_PROJECT_DIR``) set, for ``timeout`` seconds (default 60).

Exit codes: 0 is fine (``UserPromptSubmit``: stdout is added to the prompt the agent sees);
2 blocks, with stderr as the reason (``PreToolUse`` refuses the call and tells the agent why,
``PostToolUse`` tells the agent, ``UserPromptSubmit`` stops the run, ``Stop`` makes the agent
continue); anything else is a failed hook: the user sees a notice and the run goes on.

On exit 0, stdout that is a JSON object can say more: ``"decision": "block"`` with ``"reason"``
(as exit 2); ``"hookSpecificOutput"`` with ``"permissionDecision"`` (``allow`` skips the
confirmation, ``ask`` always asks, ``deny`` blocks), ``"permissionDecisionReason"`` and
``"additionalContext"`` (text for the agent); ``"continue": false`` with ``"stopReason"`` ends
the run; ``"systemMessage"`` is shown to the user.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bunnyagent.core.agent.tools.subprocess_cancel import run_subprocess_cancellable
from bunnyagent.core.event import AgentEvent, EventType
from bunnyagent.core.paths import data_dir, workspace_data_dir

logger = logging.getLogger(__name__)

EVENTS = ("PreToolUse", "PostToolUse", "UserPromptSubmit", "Stop", "SubagentStop")
TOOL_EVENTS = frozenset({"PreToolUse", "PostToolUse"})
DEFAULT_TIMEOUT = 60
MAX_TIMEOUT = 600
MAX_STOP_CONTINUATIONS = 3
HOOKS_FILE = "hooks.json"
# How much of a hook's output reaches the agent or the user, and of a tool result reaches a hook.
_MAX_FEEDBACK = 4000
_MAX_TOOL_RESPONSE = 20000


@dataclass(frozen=True)
class Hook:
    event: str
    command: str
    matcher: str = ""
    timeout: int = DEFAULT_TIMEOUT
    source: str = "user"  # "user" or "project"

    def matches(self, tool_name: str | None) -> bool:
        if self.event not in TOOL_EVENTS or self.matcher in ("", "*"):
            return True
        return bool(tool_name) and re.fullmatch(self.matcher, tool_name or "", re.IGNORECASE) is not None


def user_hooks_path() -> Path:
    return data_dir(create=False) / HOOKS_FILE


def project_hooks_path(workspace: str | os.PathLike[str]) -> Path:
    return workspace_data_dir(workspace) / HOOKS_FILE


def parse_hooks(data: Any, source: str = "user") -> tuple[list[Hook], list[str]]:
    """The hooks a parsed hooks file defines, and the problems that made parts of it unusable."""
    problems: list[str] = []
    if isinstance(data, dict) and "hooks" in data:
        data = data["hooks"]
    if not isinstance(data, dict):
        return [], ['the file must be a JSON object: {"hooks": {"PreToolUse": [...], ...}}']
    hooks: list[Hook] = []
    for event, groups in data.items():
        if event not in EVENTS:
            problems.append(f"unknown event {event!r} (use one of {', '.join(EVENTS)})")
            continue
        if not isinstance(groups, list):
            problems.append(f"{event}: expected a list of {{matcher, hooks}} groups")
            continue
        for index, group in enumerate(groups, start=1):
            where = f"{event} #{index}"
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                problems.append(f'{where}: expected {{"matcher": ..., "hooks": [...]}}')
                continue
            matcher = str(group.get("matcher") or "")
            if matcher not in ("", "*"):
                try:
                    re.compile(matcher)
                except re.error as exc:
                    problems.append(f"{where}: matcher {matcher!r} is not a valid regular expression ({exc})")
                    continue
            for spec in group["hooks"]:
                if not isinstance(spec, dict) or spec.get("type", "command") != "command":
                    problems.append(f'{where}: only {{"type": "command", "command": ...}} hooks are supported')
                    continue
                command = spec.get("command")
                if not isinstance(command, str) or not command.strip():
                    problems.append(f"{where}: a hook has no command")
                    continue
                timeout = spec.get("timeout", DEFAULT_TIMEOUT)
                if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
                    problems.append(f"{where}: timeout must be a positive number of seconds")
                    continue
                hooks.append(Hook(event, command, matcher, min(int(timeout) or 1, MAX_TIMEOUT), source))
    return hooks, problems


# path -> ((mtime_ns, size), hooks, problems): a tool call only stats the files.
_cache: dict[str, tuple[tuple[int, int], list[Hook], list[str]]] = {}


def read_hooks_file(path: Path, source: str) -> tuple[list[Hook], list[str]]:
    try:
        stat = path.stat()
    except OSError:
        _cache.pop(str(path), None)
        return [], []
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _cache.get(str(path))
    if cached and cached[0] == key:
        return cached[1], cached[2]
    try:
        hooks, problems = parse_hooks(json.loads(path.read_text(encoding="utf-8") or "{}"), source)
    except (OSError, ValueError) as exc:
        hooks, problems = [], [f"{path} is not valid JSON: {exc}"]
    if problems:
        logger.warning("Hooks file %s: %s", path, "; ".join(problems))
    _cache[str(path)] = (key, hooks, problems)
    return hooks, problems


def load_hooks(workspace: str | os.PathLike[str] | None) -> tuple[list[Hook], list[str]]:
    """Every hook that applies in ``workspace``: the user's, then the project's."""
    hooks, problems = read_hooks_file(user_hooks_path(), "user")
    if workspace:
        project_file = project_hooks_path(workspace)
        if project_file.resolve() != user_hooks_path().resolve():
            more, more_problems = read_hooks_file(project_file, "project")
            hooks, problems = hooks + more, problems + more_problems
    return hooks, problems


@dataclass
class HookOutcome:
    """What the hooks of one event decided, combined."""

    block_reason: str = ""
    permission: str = ""  # PreToolUse: "allow", "ask" or "deny"
    context: str = ""  # text for the agent
    stop_reason: str | None = None  # set: end the run
    notices: list[str] = field(default_factory=list)  # for the user

    @property
    def blocked(self) -> bool:
        return bool(self.block_reason)


_PERMISSION_RANK = {"": 0, "allow": 1, "ask": 2, "deny": 3}


def _clip(text: str, limit: int = _MAX_FEEDBACK) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + " …"


def _label(hook: Hook) -> str:
    command = hook.command.strip().splitlines()[0]
    return command if len(command) <= 60 else command[:57] + "..."


def _read_output(hook: Hook, outcome: HookOutcome, stdout: str) -> None:
    """Apply an exit-0 hook's stdout: a JSON object, or plain text."""
    text = stdout.strip()
    data: Any = None
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
    if not isinstance(data, dict):
        if text and hook.event == "UserPromptSubmit":
            outcome.context = "\n".join(part for part in (outcome.context, _clip(text)) if part)
        return
    if data.get("continue") is False:
        outcome.stop_reason = str(data.get("stopReason") or f"a {hook.event} hook ended the run")
    if data.get("systemMessage"):
        outcome.notices.append(_clip(str(data["systemMessage"]), 500))
    reason = str(data.get("reason") or "")
    if data.get("decision") == "block":
        outcome.block_reason = "\n".join(p for p in (outcome.block_reason, _clip(reason) or "blocked by a hook") if p)
    elif data.get("decision") == "approve" and hook.event == "PreToolUse":
        _raise_permission(outcome, "allow")
    specific = data.get("hookSpecificOutput")
    if isinstance(specific, dict):
        decision = specific.get("permissionDecision")
        if hook.event == "PreToolUse" and decision in ("allow", "ask", "deny"):
            _raise_permission(outcome, decision)
            if decision == "deny":
                why = _clip(str(specific.get("permissionDecisionReason") or "")) or "denied by a hook"
                outcome.block_reason = "\n".join(p for p in (outcome.block_reason, why) if p)
        extra = specific.get("additionalContext")
        if extra:
            outcome.context = "\n".join(part for part in (outcome.context, _clip(str(extra))) if part)


def _raise_permission(outcome: HookOutcome, permission: str) -> None:
    if _PERMISSION_RANK[permission] > _PERMISSION_RANK[outcome.permission]:
        outcome.permission = permission


async def _run_one(hook: Hook, payload: dict[str, Any], context: Any, outcome: HookOutcome) -> None:
    workspace = str(getattr(context, "workspace", "") or os.getcwd())
    env = {
        **os.environ,
        "BUNNY_PROJECT_DIR": workspace,
        "CLAUDE_PROJECT_DIR": workspace,
        "BUNNY_HOOK_EVENT": hook.event,
    }
    result = await run_subprocess_cancellable(
        hook.command,
        cwd=workspace if os.path.isdir(workspace) else None,
        timeout=hook.timeout,
        cancel_event=getattr(context, "cancel_event", None),
        env=env,
        shell=True,
        input=json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
    )
    stdout = result.stdout.decode("utf-8", errors="replace")
    stderr = result.stderr.decode("utf-8", errors="replace")
    if result.cancelled:
        return
    if result.start_error:
        outcome.notices.append(f"{hook.event} hook `{_label(hook)}` could not start: {result.start_error}")
    elif result.timed_out:
        outcome.notices.append(f"{hook.event} hook `{_label(hook)}` timed out after {hook.timeout} s")
    elif result.returncode == 2:
        reason = _clip(stderr) or _clip(stdout) or "blocked by a hook (it gave no reason)"
        outcome.block_reason = "\n".join(part for part in (outcome.block_reason, reason) if part)
    elif result.returncode == 0:
        _read_output(hook, outcome, stdout)
    else:
        detail = _clip(stderr, 300) or _clip(stdout, 300)
        outcome.notices.append(
            f"{hook.event} hook `{_label(hook)}` failed (exit {result.returncode})" + (f": {detail}" if detail else "")
        )


def tool_response_text(result: Any) -> str:
    """A tool result as text for PostToolUse (images left out), cut to a size a hook can take."""
    if isinstance(result, list):
        text = "\n".join(
            str(part.get("text", "")) for part in result if isinstance(part, dict) and part.get("type") == "text"
        )
    elif isinstance(result, dict):
        text = json.dumps(result, ensure_ascii=False, default=str)
    else:
        text = str(result)
    return text if len(text) <= _MAX_TOOL_RESPONSE else text[:_MAX_TOOL_RESPONSE] + " …"


async def run_hooks(event: str, context: Any, payload: dict[str, Any], *, tool_name: str | None = None) -> HookOutcome:
    """Run the hooks for ``event`` (in parallel) and combine what they decided.

    Without hooks for the event this only stats the two hooks files. Blocks, failures
    and messages for the user are announced as AGENT_INFO notices.
    """
    outcome = HookOutcome()
    hooks, _problems = load_hooks(getattr(context, "workspace", None))
    selected = [hook for hook in hooks if hook.event == event and hook.matches(tool_name)]
    if not selected:
        return outcome
    metadata = getattr(context, "metadata", None) or {}
    full_payload = {
        "session_id": metadata.get("session_id", ""),
        "cwd": str(getattr(context, "workspace", "") or ""),
        "hook_event_name": event,
        "agent": getattr(context, "current_agent", "") or "",
        **payload,
    }
    await asyncio.gather(*(_run_one(hook, full_payload, context, outcome) for hook in selected))
    what = f" {tool_name}" if tool_name else ""
    if outcome.blocked:
        verb = {"PreToolUse": "blocked", "UserPromptSubmit": "stopped the run", "PostToolUse": "flagged"}.get(
            event, "asked the agent to continue"
        )
        outcome.notices.append(f"{event} hook {verb}{what}: {_clip(outcome.block_reason, 300)}")
    if outcome.stop_reason is not None:
        outcome.notices.append(f"{event} hook ended the run: {_clip(outcome.stop_reason, 300)}")
    bus = getattr(context, "event_bus", None)
    for notice in outcome.notices:
        logger.info("hook: %s", notice)
        if bus is not None:
            try:
                await bus.emit(AgentEvent(type=EventType.AGENT_INFO, data={"message": f"🪝 {notice}", "hook": event}))
            except Exception:
                logger.debug("Failed to announce a hook notice", exc_info=True)
    return outcome


def stop_run(context: Any, reason: str) -> None:
    """End the run at the next safe point because a hook said ``"continue": false``."""
    metadata = getattr(context, "metadata", None)
    if isinstance(metadata, dict):
        metadata["_hook_stop_reason"] = f"Stopped by a hook: {reason}"
    request_cancel = getattr(context, "request_cancel", None)
    if callable(request_cancel):
        request_cancel()


def hook_feedback(outcome: HookOutcome, event: str) -> str:
    """What the hooks of ``event`` tell the agent, as one note (or "")."""
    # Labelled as the user's own setup: models treat unlabelled injected text as untrusted.
    parts = [f"[From the user's own {event} hook] {text}" for text in (outcome.block_reason, outcome.context) if text]
    return "\n".join(parts)


def add_hook_feedback(result: Any, outcome: HookOutcome) -> Any:
    """``result`` of a tool call with the PostToolUse hooks' feedback appended."""
    note = hook_feedback(outcome, "PostToolUse")
    if not note:
        return result
    if isinstance(result, str):
        return f"{result}\n\n{note}" if result else note
    if isinstance(result, list):
        return [*result, {"type": "text", "text": note}]
    if isinstance(result, dict):
        return {**result, "hook_feedback": note}
    return f"{result}\n\n{note}"


def describe_hooks(workspace: str | os.PathLike[str] | None) -> str:
    """The active hooks as text, for ``/hooks`` in the terminal UIs."""
    hooks, problems = load_hooks(workspace)
    lines = [f"User hooks: {user_hooks_path()}"]
    if workspace:
        lines.append(f"Project hooks: {project_hooks_path(workspace)}")
    if not hooks:
        lines.append("No hooks are set.")
    for hook in hooks:
        matcher = f" [{hook.matcher}]" if hook.event in TOOL_EVENTS and hook.matcher not in ("", "*") else ""
        lines.append(f"- {hook.event}{matcher} ({hook.source}, {hook.timeout} s): {hook.command}")
    lines += [f"! {problem}" for problem in problems]
    return "\n".join(lines)
