from unittest.mock import AsyncMock

import pytest

from bunnyagent.serve.api import chatgpt_auth, provider


@pytest.mark.asyncio
async def test_codex_metadata_reaches_provider_models(monkeypatch):
    cache = {"slug": None, "slugs": None, "context": {}, "efforts": {}, "fetched_at": 0.0}
    monkeypatch.setattr(chatgpt_auth, "_codex_model_cache", cache)
    monkeypatch.setattr(chatgpt_auth, "get_chatgpt_access_token", AsyncMock(return_value="token"))
    monkeypatch.setattr(chatgpt_auth, "_register_dynamic_model_cost", lambda *args: None)

    class Response:
        status_code = 200

        def json(self):
            return {"models": [{"slug": "model-a", "supported_reasoning_levels": [
                {"effort": "low"}, {"effort": "xhigh"}, {"bad": "ignored"}
            ]}, {"slug": "model-b", "supported_reasoning_levels": []}]}

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(chatgpt_auth.httpx, "AsyncClient", Client)
    await chatgpt_auth._fetch_codex_models()
    assert cache["efforts"] == {"model-a": ["low", "xhigh"], "model-b": []}
    from types import SimpleNamespace
    monkeypatch.setattr(provider, "get_provider", AsyncMock(return_value=SimpleNamespace(provider_type="chatgpt", extra={})))
    result = await provider.get_provider_models("codex", user=None)
    assert result[0]["reasoning_efforts"] == ["low", "xhigh"]
    assert result[1]["reasoning_efforts"] == []


def test_deepseek_publishes_its_effort_levels_and_default():
    entry = {"id": "deepseek-flash", "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"}}
    assert provider.published_efforts(entry, "deepseek") == {
        "reasoning_efforts": ["none", "low", "high", "max"],  # none: thinking off, accepted but not listed
        "default_reasoning_effort": "high",
    }
    # Another provider using the same shape gets exactly what it lists.
    assert provider.published_efforts(entry, "custom") == {
        "reasoning_efforts": ["low", "high", "max"],
        "default_reasoning_effort": "high",
    }
    assert provider.published_efforts({"id": "x"}, "deepseek") == {}
    assert provider.published_efforts({"effort": {"supported_levels": []}}, "deepseek") == {}
    assert provider.published_efforts({"effort": {"supported_levels": ["low"], "default_level": "max"}}, "custom") == {
        "reasoning_efforts": ["low"]
    }


@pytest.mark.asyncio
async def test_provider_models_carry_the_published_levels(monkeypatch):
    from types import SimpleNamespace

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [
                {"id": "deepseek-flash", "owned_by": "deepseek",
                 "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"}},
                {"id": "plain-model", "owned_by": "deepseek"},
            ]}

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, *args, **kwargs):
            return Response()

    deepseek = SimpleNamespace(provider_type="deepseek", extra={}, api_key="k", base_url="https://api.deepseek.com/v1")
    monkeypatch.setattr(provider, "get_provider", AsyncMock(return_value=deepseek))
    monkeypatch.setattr(provider.httpx, "AsyncClient", Client)
    import bunnyagent.core.proxy as proxy

    monkeypatch.setattr(proxy, "resolve_llm_proxy", AsyncMock(return_value=""))
    result = await provider.get_provider_models("deepseek", user=None)
    assert result[0]["reasoning_efforts"] == ["none", "low", "high", "max"]
    assert result[0]["default_reasoning_effort"] == "high"
    assert "reasoning_efforts" not in result[1]  # nothing published: the frontend's own list applies
