"""Settings → Hooks: read and write the hooks files (core/agent/hooks.py).

``GET /api/hooks?workspace=...`` returns both files (yours and the project's), the hooks
that apply in that workspace and the problems in them. ``PUT /api/hooks`` saves one file
after checking it; empty text deletes it. Hooks run shell commands, like the MCP servers
any signed-in user can already configure.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from bunnyagent.core.agent.hooks import (
    EVENTS,
    load_hooks,
    parse_hooks,
    project_hooks_path,
    user_hooks_path,
)
from bunnyagent.core.database import User
from bunnyagent.serve.deps import get_current_user

router = APIRouter(prefix="/hooks", tags=["hooks"])


class HooksFile(BaseModel):
    scope: Literal["user", "project"]
    path: str
    exists: bool
    text: str


class HookInfo(BaseModel):
    event: str
    matcher: str
    command: str
    timeout: int
    source: str


class HooksResponse(BaseModel):
    workspace: str
    events: list[str]
    files: list[HooksFile]
    hooks: list[HookInfo]
    problems: list[str]


class SaveHooksRequest(BaseModel):
    scope: Literal["user", "project"]
    text: str
    workspace: str | None = None


def _workspace(raw: str | None) -> Path:
    """The project folder a request is about (the server's workspace by default)."""
    from bunnyagent.core.config import settings
    from bunnyagent.serve.api.files import _require_allowed_path

    if not raw or not raw.strip():
        return settings.workspace.resolve()
    folder = _require_allowed_path(Path(raw).expanduser().resolve())
    if not folder.is_dir():
        raise HTTPException(status_code=404, detail=f"No such folder: {folder}")
    return folder


def _file(scope: Literal["user", "project"], path: Path) -> HooksFile:
    try:
        text = path.read_text(encoding="utf-8")
        exists = True
    except OSError:
        text, exists = "", False
    return HooksFile(scope=scope, path=str(path), exists=exists, text=text)


def _response(workspace: Path) -> HooksResponse:
    hooks, problems = load_hooks(workspace)
    return HooksResponse(
        workspace=str(workspace),
        events=list(EVENTS),
        files=[_file("user", user_hooks_path()), _file("project", project_hooks_path(workspace))],
        hooks=[
            HookInfo(event=h.event, matcher=h.matcher, command=h.command, timeout=h.timeout, source=h.source)
            for h in hooks
        ],
        problems=problems,
    )


@router.get("", response_model=HooksResponse)
async def get_hooks(workspace: str | None = None, user: User = Depends(get_current_user)) -> HooksResponse:
    return _response(_workspace(workspace))


@router.put("", response_model=HooksResponse)
async def save_hooks(req: SaveHooksRequest, user: User = Depends(get_current_user)) -> HooksResponse:
    folder = _workspace(req.workspace)
    path = user_hooks_path() if req.scope == "user" else project_hooks_path(folder)
    text = req.text.strip()
    if not text:
        path.unlink(missing_ok=True)
        return _response(folder)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=[f"Not valid JSON: {exc}"]) from exc
    _hooks, problems = parse_hooks(data, req.scope)
    if problems:
        raise HTTPException(status_code=422, detail=problems)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    return _response(folder)
