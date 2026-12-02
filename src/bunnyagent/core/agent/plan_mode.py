"""Plan mode: the agent researches and proposes a plan; nothing changes until the user approves.

The user switches it on for a message (``PromptRequest.plan_mode``, ``/plan`` in the
terminal UI), which sets ``AgentContext.plan_mode``. While it is on:

- ``ToolRegistry.execute`` asks :func:`plan_mode_refusal` before a tool runs: only the
  tools in :data:`PLAN_MODE_TOOLS` run, and ``bash`` only read-only commands
  (:func:`reference_projects.is_read_only_command`). Anything else, MCP and custom tools
  included, is refused before the user is asked to approve it or a molt snapshot is taken.
- Every model request ends with :func:`plan_mode_note` (added by
  ``loop.with_plan_mode_note``, never stored in the history).
- The main agent of a chat gets ``exit_plan_mode`` (tools/exit_plan_mode.py): it shows
  the plan to the user, and their approval turns plan mode off for the rest of the run.
- Sub-agents inherit the flag (``spawn_sub_agent``) and report proposed changes instead.

Like reference projects, this is a guard against mistakes, not a sandbox: a read-only
command is judged by its words, and helpers in :data:`PLAN_MODE_TOOLS` are trusted.
"""

from __future__ import annotations

from typing import Any

from bunnyagent.core.agent.reference_projects import is_read_only_command

# The answers of the approval card (the web UI shows them as buttons; anything else the
# user types is feedback on the plan).
APPROVE = "Approve and start"
REVISE = "Keep planning"
OPTIONS = [APPROVE, REVISE]
# The answer when the user wrote a chat message instead of using the card: the message
# itself reaches the agent right after (serve/api/input.end_pending_plan_approval).
REPLIED_IN_CHAT = "<replied in a chat message>"

# Tools that only read, look things up or keep this run's own notes. Helpers
# (delegate_task, run_pipeline, ...) run in plan mode too: spawn_sub_agent passes it on.
PLAN_MODE_TOOLS = frozenset(
    {
        # files and code
        "read",
        "glob",
        "grep",
        "code_search",
        "code_nav",
        "diagnostics",
        "git_status",
        "git_diff",
        # the web
        "web_search",
        "web_scrape",
        "browser_navigate",
        "browser_extract",
        "browser_screenshot",
        "browser_scroll",
        "browser_close",
        "collab_browser_observe",
        "collab_browser_history",
        "collab_browser_screenshot",
        "collab_browser_scroll",
        "collab_browser_wait_for",
        "computer_observe",
        # what BunnyAgent already knows
        "memory_recall",
        "memory_list",
        "conversation_search",
        "agent_runs_inspect",
        "workmode_inspect",
        "spreadsheet_read",
        "analyze_image",
        "list_agents",
        "tool_search",
        "skill",
        # per-chat tools that only read (their siblings that change something stay out)
        "get_goal",
        "molt_diff",
        "todo_list",
        "task_list",
        # this run's own state and the team's shared notes
        "plan_update",
        "shared_get",
        "shared_list",
        "shared_put",
        "bash_output",
        "bash_stop",
        # asking the user, and the plan itself
        "ask_question",
        "exit_plan_mode",
        # helpers and handovers stay in plan mode
        "delegate_task",
        "delegate_parallel",
        "run_pipeline",
        "handoff_to",
        "switch_agent",
        "request_help",
        "plan_task",
    }
)

_SHELL_RULE = (
    "In plan mode bash runs only read-only commands (ls, find, cat, head, grep, wc, git log/show/diff/status, "
    "...; no redirects except to /dev/null, no command substitution, nothing that runs code, tests or builds)."
)


def is_sub_agent(context: Any) -> bool:
    return (getattr(context, "metadata", None) or {}).get("_sub_agent_depth", 0) > 0


def can_ask_for_approval(context: Any) -> bool:
    """Whether this run's agent can show its plan to the user (and so gets exit_plan_mode)."""
    return bool(getattr(context, "plan_mode", False)) and getattr(context, "plan_approval_callback", None) is not None


def _what_to_do_instead(context: Any) -> str:
    if is_sub_agent(context):
        return "Describe the change you would make in your report instead."
    if can_ask_for_approval(context):
        return "Put it in your plan instead, and call exit_plan_mode when the plan is ready."
    return "Put it in your plan instead; the user turns plan mode off when you should carry it out."


def plan_mode_refusal(tool_name: str, arguments: dict[str, Any], context: Any) -> str | None:
    """The error for a call plan mode doesn't allow, or None when it may run."""
    if not getattr(context, "plan_mode", False):
        return None
    if tool_name == "bash":
        command = arguments.get("command")
        if isinstance(command, str) and is_read_only_command(command):
            return None
        return f"Error: plan mode is on, and this command could change something. {_SHELL_RULE} " + _what_to_do_instead(
            context
        )
    if tool_name in PLAN_MODE_TOOLS:
        return None
    return (
        f"Error: plan mode is on, and {tool_name} could change something, so it doesn't run until the user "
        "approves a plan. " + _what_to_do_instead(context)
    )


def plan_mode_note(context: Any) -> str:
    """The reminder that ends every model request while plan mode is on, or ""."""
    if not getattr(context, "plan_mode", False):
        return ""
    rules = (
        "Only read and research: read and search files, run read-only shell commands, look things up"
        + (", ask the user with ask_question when a choice is theirs" if not is_sub_agent(context) else "")
        + ". Don't edit or create files, run code, tests or builds, commit, or change anything else: "
        "such calls are refused."
    )
    contents = (
        "what you will change and where (files, functions), the steps in order, and how you will check the "
        "result. Keep it as short as the task allows."
    )
    if is_sub_agent(context):
        return (
            "[Plan mode] The user hasn't approved any change yet. "
            + rules
            + " In your report, say what you found and the changes you would make."
        )
    if can_ask_for_approval(context):
        return (
            "[Plan mode] The user wants to see and approve a plan before anything changes. "
            + rules
            + " When you understand the task, call exit_plan_mode with your plan: "
            + contents
            + " The user approves it, and you then carry it out, or tells you what to change."
        )
    return (
        "[Plan mode] The user wants a plan before anything changes. "
        + rules
        + " When you understand the task, reply with your plan: "
        + contents
        + " The user turns plan mode off when you should carry it out."
    )


def toggle_plan_mode(context: Any, arg: str = "") -> str:
    """The terminal UIs' ``/plan [on|off]``: switch plan mode and say what it means there.

    The terminal has no approval card, so the agent replies with its plan and the user
    switches plan mode off to let it carry the plan out.
    """
    wanted = arg.strip().lower()
    context.plan_mode = (wanted == "on") if wanted in ("on", "off") else not context.plan_mode
    if context.plan_mode:
        return (
            "Plan mode on: the agent only reads and researches, then replies with a plan. "
            "Type /plan again to let it carry the plan out."
        )
    return "Plan mode off: the agent may change files and run commands again."
