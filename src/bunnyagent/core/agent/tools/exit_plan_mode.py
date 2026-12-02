"""``exit_plan_mode``: show the plan to the user and wait for their approval.

Offered only while plan mode is on and someone can approve (see
``plan_mode.can_ask_for_approval``; the loop leaves it out of every other request).
Approval turns plan mode off for the rest of the run, so the agent carries the plan
out in the same turn; anything else keeps it planning.
"""

from __future__ import annotations

import logging
from typing import Any

from bunnyagent.core.agent.plan_mode import APPROVE, REPLIED_IN_CHAT, REVISE
from bunnyagent.core.agent.tools.registry import registry
from bunnyagent.core.event import AgentEvent, EventType

logger = logging.getLogger(__name__)


@registry.register(
    name="exit_plan_mode",
    description=(
        "Plan mode only: show the user your plan and ask them to approve it, once you have researched enough "
        "to know what to change. If they approve, plan mode ends and you carry the plan out right away; "
        "otherwise you get their feedback and stay in plan mode."
    ),
    parameters={
        "type": "object",
        "properties": {
            "plan": {
                "type": "string",
                "description": (
                    "The plan in Markdown, written for the user: the goal in a sentence, the changes (files and "
                    "what changes in each), the steps in order, and how you will check the result. Short code "
                    "snippets only where they make a change clear."
                ),
            },
        },
        "required": ["plan"],
    },
    metadata={"source": "builtin", "category": "planning"},
)
async def exit_plan_mode(plan: str, context: Any = None) -> str:
    if context is None:
        return "Error: exit_plan_mode requires a running agent"
    if not context.plan_mode:
        return "Plan mode is off, so no approval is needed: carry on with the task."
    plan = (plan or "").strip()
    if not plan:
        return "Error: the plan is empty. Write it in the plan argument."
    callback = context.plan_approval_callback
    if callback is None:
        return (
            "Nobody can approve a plan in this run. End your turn with the plan as your reply; the user turns "
            "plan mode off when you should carry it out."
        )
    answer = (await callback(plan)).strip()
    if answer == APPROVE:
        context.plan_mode = False
        try:
            await context.event_bus.emit(
                AgentEvent(
                    type=EventType.PLAN_MODE_CHANGED,
                    data={"plan_mode": False, "session_id": context.metadata.get("session_id", "")},
                )
            )
        except Exception:
            logger.debug("Failed to announce the end of plan mode", exc_info=True)
        checklist = (
            " For more than about three steps, record them with plan_update first and keep it current."
            if context.tool_registry.get("plan_update")
            else ""
        )
        return "The user approved the plan. Plan mode is off: carry the plan out now." + checklist
    if not answer:
        return (
            "The user hasn't answered yet. End your turn: say in one line that the plan is waiting for their "
            "approval. Plan mode stays on."
        )
    if answer == REPLIED_IN_CHAT:
        return (
            "The user answered with a chat message instead of the approval card; it follows. Plan mode stays on: "
            "revise the plan if they asked for changes, then call exit_plan_mode again (also when they agreed: "
            "approving takes their click)."
        )
    if answer == REVISE:
        return (
            "The user wants you to keep planning. Plan mode stays on: if it isn't clear what to change, ask them "
            "with ask_question; then call exit_plan_mode again with the revised plan."
        )
    return (
        f"The user didn't approve the plan yet. Their feedback:\n{answer}\n\nPlan mode stays on: revise the plan "
        "(research more if needed), then call exit_plan_mode again."
    )
