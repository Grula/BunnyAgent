from __future__ import annotations

import asyncio
import datetime
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from bunnyagent.core.database import User, get_db
from bunnyagent.core.event import AgentEvent, EventBus, EventType
from bunnyagent.core.timeutil import utcnow
from bunnyagent.serve.deps import get_current_user, get_owned_conversation

router = APIRouter(prefix="/sessions/{session_id}", tags=["input"])

logger = logging.getLogger(__name__)

INPUT_TTL_SECONDS = 300

# input_id → (future, the USER_INPUT_REQUEST payload, re-sent when the page reconnects)
_pending_inputs: dict[str, tuple[asyncio.Future[str], dict]] = {}


async def request_user_input(
    event_bus: EventBus,
    session_id: str,
    question: str,
    options: list[str] | None = None,
    user_id: int = 1,
    multiple: bool = False,
    *,
    kind: str | None = None,
    title: str | None = None,
    ttl_seconds: int = INPUT_TTL_SECONDS,
) -> asyncio.Future[str]:
    """Ask the user in the chat; the future resolves with their answer.

    ``kind`` tells the web UI how to show it ("plan": the question is a plan in
    Markdown, see core/agent/plan_mode.py); ``title`` labels the request in the task
    list and push notifications (default: the start of the question).
    """
    input_id = uuid.uuid4().hex[:12]
    future: asyncio.Future[str] = asyncio.Future()
    data: dict = {
        "input_id": input_id,
        "question": question,
        "session_id": session_id,
    }
    if options:
        data["options"] = options
    if multiple:
        data["multiple"] = True
    if kind:
        data["kind"] = kind
    _pending_inputs[input_id] = (future, data)
    label = (title or question)[:200]

    # Trusted work system: persist a TaskRequest so the question survives
    # restarts; the Future above is only a live bridge.
    try:
        from bunnyagent.core.database import async_session_factory
        from bunnyagent.core.task.request_service import create_request, register_live_future

        async with async_session_factory() as db:
            await create_request(
                db,
                user_id=user_id,
                request_type="choice" if options else "input",
                request_key=input_id,
                title=label,
                session_id=session_id,
                question=question,
                options=options,
                risk_level="low",
                expires_at=utcnow() + datetime.timedelta(seconds=ttl_seconds + 10),
            )
        register_live_future(input_id, future)
    except Exception:
        logger.exception("Failed to persist TaskRequest for input %s", input_id)

    # Push channel: creation-time push so chat-level ask_question reaches the
    # phone even without a task_id (no task_updated event will fire).
    try:
        import asyncio as _asyncio

        from bunnyagent.core.push import notify_request_created

        _asyncio.get_running_loop().create_task(
            notify_request_created(
                request_key=input_id,
                request_type="choice" if options else "input",
                title=label,
                body=question,
                session_id=session_id,
            )
        )
    except Exception:
        logger.debug("input push hook failed (non-fatal)", exc_info=True)

    await event_bus.emit(
        AgentEvent(
            type=EventType.USER_INPUT_REQUEST,
            data=dict(data),
        )
    )
    return future


def pop_pending(input_id: str) -> asyncio.Future[str] | None:
    entry = _pending_inputs.pop(input_id, None)
    return entry[0] if entry else None


async def end_pending_plan_approval(db: AsyncSession, session_id: str, user_id: int, event_bus: EventBus) -> bool:
    """End the wait of this chat's plan approval because the user wrote a chat message instead.

    Without this the message would wait behind the card until it is answered or times out.
    The waiting ``exit_plan_mode`` gets ``plan_mode.REPLIED_IN_CHAT`` and the agent reads the
    queued message next; the card is withdrawn on every device.
    """
    from bunnyagent.core.agent.plan_mode import REPLIED_IN_CHAT
    from bunnyagent.core.task.request_service import decide_request

    keys = [
        key
        for key, (future, data) in _pending_inputs.items()
        if data.get("session_id") == session_id and data.get("kind") == "plan" and not future.done()
    ]
    for key in keys:
        future = pop_pending(key)
        if future is not None and not future.done():
            future.set_result(REPLIED_IN_CHAT)  # before the request is closed, which would answer ""
        try:
            await decide_request(db, key, user_id, "cancel")
        except LookupError:
            pass
        await event_bus.emit(
            AgentEvent(
                type=EventType.REQUEST_RESOLVED,
                data={"request_key": key, "input_id": key, "decision": "cancel", "session_id": session_id},
            )
        )
    return bool(keys)


def get_pending_for_session(session_id: str) -> list[dict]:
    """Return all pending (unanswered) user_input requests for a session.

    Used by the SSE endpoint to re-emit pending requests on reconnect,
    so that page refresh doesn't lose the input UI.
    """
    return [
        dict(data)
        for future, data in _pending_inputs.values()
        if data.get("session_id") == session_id and not future.done()
    ]


class UserInputRequest(BaseModel):
    input_id: str
    answer: str


@router.post("/user-input")
async def submit_user_input(
    session_id: str,
    req: UserInputRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_owned_conversation(db, session_id, user)

    future = pop_pending(req.input_id)

    # Persistent decision first: records the answer exactly once and
    # resolves any live bridge Future.
    from bunnyagent.core.task.request_service import decide_request

    decided = None
    try:
        decided = await decide_request(db, req.input_id, user.id, "answer", answer=req.answer)
    except LookupError:
        pass

    if not future or future.done():
        if decided is None:
            raise HTTPException(status_code=404, detail="Input request not found or expired")
        if decided["status"] == "expired":
            raise HTTPException(status_code=409, detail="Input request expired")
        return {"status": "ok", "future_resolved": decided.get("future_resolved", False)}

    if not (decided and decided.get("future_resolved")) and not future.done():
        future.set_result(req.answer)
    return {"status": "ok"}
