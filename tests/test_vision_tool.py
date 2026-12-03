"""analyze_image: agents whose model can't see ask the vision model chosen in Settings."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import bunnyagent.core  # noqa: F401  (registers the built-in tools)
import bunnyagent.core.database as db
import bunnyagent.core.provider_store as provider_store
from bunnyagent.core.agent import loop
from bunnyagent.core.agent.context import AgentContext
from bunnyagent.core.agent.tools import vision
from bunnyagent.core.agent.tools.registry import registry
from bunnyagent.core.agent.tools.tool_search import GROUPS


@pytest.fixture
async def settings_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(vision, "async_session_factory", factory)

    async def choose(model: str, provider: str) -> None:
        async with factory() as session:
            session.add_all(
                [
                    db.AppSetting(key="vision_model", value=model),
                    db.AppSetting(key="vision_model_provider", value=provider),
                ]
            )
            await session.commit()

    yield choose
    await engine.dispose()


@pytest.fixture
def screenshot(tmp_path) -> Path:
    path = tmp_path / "shot.png"
    Image.new("RGB", (8, 8), "white").save(path)
    return path


@pytest.fixture
def vision_provider(monkeypatch):
    """A provider named 'visionco' and a stand-in for its model."""
    calls: list[dict] = []
    state = {"enabled": True, "answer": "A login form; the Save button is greyed out.", "fail": None}

    async def get_provider(name):
        if name != "visionco":
            return None
        return SimpleNamespace(
            name=name, provider_type="openai", api_key="k", base_url="", enabled=state["enabled"], extra={}
        )

    async def resolve_litellm_params(provider):
        return {"api_key": provider.api_key}

    async def acompletion(**kwargs):
        calls.append(kwargs)
        if state["fail"]:
            raise RuntimeError(state["fail"])
        message = SimpleNamespace(content=state["answer"])
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setattr(provider_store, "get_provider", get_provider)
    monkeypatch.setattr(provider_store, "resolve_litellm_params", resolve_litellm_params)
    monkeypatch.setattr(vision, "litellm", SimpleNamespace(acompletion=acompletion))
    return SimpleNamespace(calls=calls, state=state)


async def test_without_a_vision_model_it_says_where_to_set_one(settings_db, screenshot):
    result = await vision.analyze_image(str(screenshot), "What does it show?")
    assert result.startswith("Error:") and "Settings" in result and "Vision model" in result


async def test_it_asks_the_chosen_model_about_the_image(settings_db, screenshot, vision_provider):
    await settings_db("gpt-vision", "visionco")

    result = await vision.analyze_image(str(screenshot), "Is the Save button enabled?")

    assert result == "[gpt-vision looked at shot.png]\nA login form; the Save button is greyed out."
    call = vision_provider.calls[0]
    assert call["model"] == "openai/gpt-vision" and call["api_key"] == "k"
    text, image = call["messages"][0]["content"]
    assert text == {"type": "text", "text": "Is the Save button enabled?"}
    assert image["type"] == "image_url" and image["image_url"]["url"].startswith("data:image/")


async def test_a_workspace_relative_path_and_the_default_question(settings_db, screenshot, vision_provider):
    await settings_db("gpt-vision", "visionco")
    context = AgentContext(workspace=screenshot.parent)

    await vision.analyze_image("shot.png", context=context)

    assert "every piece of visible text" in vision_provider.calls[0]["messages"][0]["content"][0]["text"]


@pytest.mark.parametrize(
    ("setup", "expected"),
    [
        ("not an image", "not an image file"),
        ("provider disabled", "missing or disabled"),
        ("provider fails", "failed: quota exceeded"),
        ("empty answer", "returned no answer"),
    ],
)
async def test_problems_come_back_as_errors(settings_db, screenshot, vision_provider, tmp_path, setup, expected):
    await settings_db("gpt-vision", "visionco")
    target = str(screenshot)
    if setup == "not an image":
        target = str(tmp_path / "notes.txt")
        Path(target).write_text("hi", encoding="utf-8")
    elif setup == "provider disabled":
        vision_provider.state["enabled"] = False
    elif setup == "provider fails":
        vision_provider.state["fail"] = "quota exceeded"
    else:
        vision_provider.state["answer"] = "   "

    result = await vision.analyze_image(target, "?")

    assert result.startswith("Error:") and expected in result


def test_it_is_registered_and_loaded_on_demand():
    assert registry.get("analyze_image") is not None
    group = next(g for g in GROUPS if "analyze_image" in g.tools)
    assert "screenshot" in group.keywords


@pytest.mark.parametrize(
    ("model", "offered"),
    [("deepseek-chat", True), ("deepseek-v4-pro", True), ("gpt-4o", False), ("deepseek-flash", False)],
)
async def test_only_models_that_cannot_see_get_it(monkeypatch, model, offered):
    seen_tools: list[set[str]] = []

    async def fake_acompletion(**kwargs):
        seen_tools.append({t["function"]["name"] for t in kwargs.get("tools") or []})

        async def stream():
            message = SimpleNamespace(content="ok", tool_calls=None, reasoning_content=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=message, finish_reason="stop")], usage=None)

        return stream()

    async def fake_provider(provider_name=None):
        return SimpleNamespace(name="mock", provider_type="openai", api_key="k", base_url="", enabled=True)

    async def no_proxy(*args, **kwargs):
        return ""

    monkeypatch.setattr(loop, "_resolve_provider", fake_provider)
    monkeypatch.setattr(
        loop, "litellm", SimpleNamespace(acompletion=fake_acompletion, exceptions=loop.litellm.exceptions)
    )
    monkeypatch.setattr("bunnyagent.core.proxy.resolve_llm_proxy", no_proxy)
    context = AgentContext(workspace=Path.cwd(), model=model, tool_registry=registry.clone(), max_iterations=1)

    await loop.run_agent(context, "Look at the screenshot shot.png and tell me what is wrong")

    assert ("analyze_image" in seen_tools[0]) is offered
