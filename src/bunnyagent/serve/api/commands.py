"""The slash-command menu's custom commands (core/agent/commands.py) for one chat.

``GET /api/commands?session_id=...`` lists your commands and the chat's project commands.
Running one needs no endpoint: the prompt endpoint expands ``/name args``.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from bunnyagent.core.agent.commands import load_commands
from bunnyagent.core.database import User, get_db
from bunnyagent.serve.deps import get_current_user, get_owned_conversation

router = APIRouter(prefix="/commands", tags=["commands"])


class CommandInfo(BaseModel):
    name: str
    description: str
    argument_hint: str
    source: str


@router.get("", response_model=list[CommandInfo])
async def list_commands(
    session_id: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CommandInfo]:
    workspace: Path | None = None
    if session_id:
        conv = await get_owned_conversation(db, session_id, user)
        raw = getattr(conv, "workspace", None)
        workspace = Path(raw) if raw else Path.cwd()
    return [
        CommandInfo(name=c.name, description=c.description, argument_hint=c.argument_hint, source=c.source)
        for c in sorted(load_commands(workspace).values(), key=lambda c: c.name)
    ]
