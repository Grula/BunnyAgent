"""Context-window lookup from the model server, and the compaction point it sets."""

from __future__ import annotations

import json

import httpx
import pytest

from crabagent.core.agent import context_window, loop
from crabagent.core.agent.context_window import discover_context_window
from crabagent.core.agent.token_limits import compression_trigger_tokens, known_model_token_limit
from crabagent.core.provider_store import ProviderInfo

pytestmark = pytest.mark.context_window_lookup


@pytest.fixture(autouse=True)
def _fresh_cache():
    context_window.clear_cache()
    yield
    context_window.clear_cache()


def _provider(base_url: str = "http://gpu.local:8081/v1", api_key: str = "secret") -> ProviderInfo:
    return ProviderInfo(
        name="local",
        display_name="Local",
        provider_type="openai",
        api_key=api_key,
        base_url=base_url,
        is_default=False,
        enabled=True,
        extra={},
    )


def _server(routes: dict[str, object], seen: list[httpx.Request] | None = None) -> httpx.MockTransport:
    """A fake server: path -> JSON body (status 200); any other path is a 404."""

    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        body = routes.get(request.url.path)
        if body is None:
            return httpx.Response(404, json={"error": "not found"})
        if isinstance(body, httpx.Response):
            return body
        return httpx.Response(200, content=json.dumps(body))

    return httpx.MockTransport(handle)


async def test_llama_cpp_props_gives_the_server_window():
    seen: list[httpx.Request] = []
    transport = _server({"/props": {"default_generation_settings": {"n_ctx": 32768}, "total_slots": 1}}, seen)

    window, source = await discover_context_window(_provider(), "/models/Inkling.gguf", transport=transport)

    assert (window, source) == (32768, "llama.cpp /props")
    assert seen[0].url.path == "/props"  # beside /v1, not under it
    assert seen[0].headers["authorization"] == "Bearer secret"


async def test_vllm_max_model_len_from_the_models_entry():
    transport = _server(
        {
            "/v1/models": {
                "data": [
                    {"id": "other-model", "max_model_len": 4096},
                    {"id": "Qwen/Qwen3-8B", "max_model_len": 40960},
                ]
            }
        }
    )

    window, source = await discover_context_window(_provider(), "Qwen/Qwen3-8B", transport=transport)

    assert (window, source) == (40960, "/models max_model_len")


async def test_models_entry_may_be_listed_by_file_path():
    transport = _server({"/v1/models": {"data": [{"id": "/home/me/models/m.gguf", "context_length": 8192}]}})

    window, _ = await discover_context_window(_provider(), "home/me/models/m.gguf", transport=transport)

    assert window == 8192


async def test_llama_cpp_training_length_is_not_the_window():
    # meta.n_ctx_train is what the model was trained for, not the -c the server runs with.
    transport = _server({"/v1/models": {"data": [{"id": "m.gguf", "meta": {"n_ctx_train": 262144}}]}})

    assert await discover_context_window(_provider(), "m.gguf", transport=transport) == (None, "")


async def test_lm_studio_loaded_context_length():
    transport = _server(
        {"/api/v0/models/qwen/qwen3-8b": {"loaded_context_length": 16384, "max_context_length": 131072}}
    )

    window, source = await discover_context_window(
        _provider("http://localhost:1234/v1"), "qwen/qwen3-8b", transport=transport
    )

    assert (window, source) == (16384, "LM Studio loaded_context_length")


@pytest.mark.parametrize(
    "props",
    [
        httpx.Response(401, json={"error": "Invalid API Key"}),
        httpx.Response(200, content=b"<html>not json</html>"),
        {"default_generation_settings": {"n_ctx": 0}},
        {"default_generation_settings": {"n_ctx": "lots"}},
    ],
)
async def test_unhelpful_answers_mean_unknown(props):
    transport = _server({"/props": props})

    assert await discover_context_window(_provider(), "m", transport=transport) == (None, "")


async def test_a_failing_server_never_raises():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("tunnel is down", request=request)

    result = await discover_context_window(_provider(), "m", transport=httpx.MockTransport(boom))

    assert result == (None, "")


async def test_no_base_url_or_chatgpt_is_not_looked_up():
    seen: list[httpx.Request] = []
    transport = _server({"/props": {"n_ctx": 1}}, seen)
    chatgpt = _provider()
    chatgpt.provider_type = "chatgpt"

    assert await discover_context_window(_provider(base_url=""), "m", transport=transport) == (None, "")
    assert await discover_context_window(chatgpt, "m", transport=transport) == (None, "")
    assert seen == []


async def test_answers_are_cached_per_server_and_model(monkeypatch):
    seen: list[httpx.Request] = []
    transport = _server({"/props": {"default_generation_settings": {"n_ctx": 32768}}}, seen)
    clock = [1000.0]
    monkeypatch.setattr(context_window.time, "monotonic", lambda: clock[0])

    await discover_context_window(_provider(), "m", transport=transport)
    await discover_context_window(_provider(), "m", transport=transport)
    assert len(seen) == 1

    await discover_context_window(_provider(), "other", transport=transport)
    assert len(seen) == 2

    clock[0] += 601  # the server may have been restarted with another -c
    await discover_context_window(_provider(), "m", transport=transport)
    assert len(seen) == 3


def test_a_server_window_leaves_room_for_the_reply():
    # 32k llama-server: compact at 24,576 (not 80% = 26,214), keeping 8,192 for the reply.
    assert compression_trigger_tokens("local/m.gguf", None, 32768) == 24576
    assert compression_trigger_tokens("local/m.gguf", None, 8192) == 6144
    # Large windows: the usual 80% share is already the lower bound.
    assert compression_trigger_tokens("local/m.gguf", None, 131072) == 104857
    # An agent's own, lower cap still wins.
    assert compression_trigger_tokens("local/m.gguf", 20000, 32768) == 20000


def test_without_a_server_window_nothing_changes():
    assert compression_trigger_tokens("deepseek-chat") == compression_trigger_tokens("deepseek-chat", None, None)
    assert known_model_token_limit("home/platypus/models/Inkling-2-Mini.gguf") is None
    assert known_model_token_limit("openai/gpt-4o") == 128_000


async def test_run_setup_records_the_window_for_an_unknown_model(monkeypatch):
    calls = []

    async def fake_lookup(provider, model_id):
        calls.append(model_id)
        return 32768, "llama.cpp /props"

    monkeypatch.setattr(loop, "discover_context_window", fake_lookup)
    context = type("Ctx", (), {})()
    context.metadata = {"context_window": 999}

    await loop._note_context_window(
        context, _provider(), "/home/platypus/models/Inkling.gguf", "/home/platypus/models/Inkling.gguf"
    )

    assert context.metadata["context_window"] == 32768
    assert calls == ["/home/platypus/models/Inkling.gguf"]


async def test_run_setup_does_not_look_up_a_known_model(monkeypatch):
    async def fake_lookup(provider, model_id):
        raise AssertionError("a known model must not be looked up")

    monkeypatch.setattr(loop, "discover_context_window", fake_lookup)
    context = type("Ctx", (), {})()
    context.metadata = {"context_window": 32768}  # left over from the previous turn of a TUI

    await loop._note_context_window(context, _provider(), "deepseek-chat", "deepseek/deepseek-chat")

    assert "context_window" not in context.metadata
