"""Ask a model server how large its context window really is.

Local OpenAI-compatible servers (llama.cpp, vLLM, LM Studio) serve models BunnyAgent
has no table entry for, and their window is whatever the server was started with
(``llama-server -c 32768``), not the model's training length. Without this such a
model falls back to the 1M default and is never compacted: the prompt grows until the
server's window is full and the reply is cut off mid-sentence.

:func:`discover_context_window` asks the server, never raises, and caches the answer
per (server, model) for a few minutes, so a server restarted with another ``-c`` is
picked up again.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from bunnyagent.core.agent.token_limits import known_model_token_limit, user_model_token_limit
from bunnyagent.core.provider_store import ProviderInfo, custom_llm_provider_for

logger = logging.getLogger(__name__)

_FOUND_TTL = 600.0  # seconds; a server can be restarted with another window
_MISSING_TTL = 300.0
_TIMEOUT = 5.0

# Window fields an OpenAI-compatible /models entry may carry: vLLM's max_model_len,
# OpenRouter-style context_length, and so on. llama.cpp's meta.n_ctx_train is left out
# on purpose: it is the training length, not the -c the server runs with.
_MODELS_FIELDS = ("max_model_len", "loaded_context_length", "context_length", "context_window", "max_context_length")

_cache: dict[tuple[str, str], tuple[float, int | None, str]] = {}


def _now() -> float:
    """The cache clock (its own function, so tests move it without touching time.monotonic)."""
    return time.monotonic()


def _root(base_url: str) -> str:
    """The server root: llama.cpp and LM Studio serve their own endpoints beside /v1."""
    url = base_url.rstrip("/")
    return url[: -len("/v1")] if url.endswith("/v1") else url


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _same_model(entry_id: str, model_id: str) -> bool:
    """Ids match exactly, or one is the other with a path prefix (servers list file paths)."""
    a, b = entry_id.strip("/"), model_id.strip("/")
    if not a or not b:
        return False
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


async def _get_json(client: httpx.AsyncClient, url: str) -> Any:
    try:
        response = await client.get(url)
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    try:
        return response.json()
    except ValueError:
        return None


async def _probe(client: httpx.AsyncClient, base_url: str, model_id: str) -> tuple[int | None, str]:
    root = _root(base_url)

    # llama.cpp: the context one request gets (the -c value, split across --parallel slots).
    props = await _get_json(client, f"{root}/props")
    if isinstance(props, dict):
        generation = props.get("default_generation_settings")
        window = _positive_int(generation.get("n_ctx")) if isinstance(generation, dict) else None
        window = window or _positive_int(props.get("n_ctx"))
        if window:
            return window, "llama.cpp /props"

    # vLLM and other servers that put the window on the model's /models entry.
    listing = await _get_json(client, f"{base_url.rstrip('/')}/models")
    entries = listing.get("data") if isinstance(listing, dict) else None
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and _same_model(str(entry.get("id") or ""), model_id):
                for field in _MODELS_FIELDS:
                    window = _positive_int(entry.get(field))
                    if window:
                        return window, f"/models {field}"

    # LM Studio's own API: the context the model is loaded with. Its max_context_length is the
    # training maximum (like llama.cpp's n_ctx_train), so a model not loaded yet is "unknown".
    loaded = await _get_json(client, f"{root}/api/v0/models/{model_id.strip('/')}")
    if isinstance(loaded, dict):
        window = _positive_int(loaded.get("loaded_context_length"))
        if window:
            return window, "LM Studio loaded_context_length"

    return None, ""


async def discover_context_window(
    provider: ProviderInfo,
    model_id: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[int | None, str]:
    """``(window, source)`` as the provider's server reports it, or ``(None, "")``.

    ``model_id`` is the id the server knows the model by (no litellm prefix). Never
    raises; answers, including "the server does not say", are cached per server and
    model. ``transport`` is for tests.
    """
    base_url = (provider.base_url or "").strip()
    if not base_url or not model_id or provider.provider_type == "chatgpt":
        return None, ""
    key = (base_url.rstrip("/"), model_id)
    now = _now()
    cached = _cache.get(key)
    if cached and cached[0] > now:
        return cached[1], cached[2]

    window, source = None, ""
    try:
        client_kwargs: dict[str, Any] = {"timeout": _TIMEOUT}
        if transport is not None:
            client_kwargs["transport"] = transport
        else:
            from bunnyagent.core.proxy import resolve_llm_proxy

            proxy = await resolve_llm_proxy(provider)
            if proxy:
                client_kwargs["proxy"] = proxy
        if provider.api_key:
            client_kwargs["headers"] = {"Authorization": f"Bearer {provider.api_key}"}
        async with httpx.AsyncClient(**client_kwargs) as client:
            window, source = await _probe(client, base_url, model_id)
    except Exception:
        logger.debug("Context window lookup failed for %s at %s", model_id, base_url, exc_info=True)

    _cache[key] = (now + (_FOUND_TTL if window else _MISSING_TTL), window, source)
    return window, source


def server_model_id(provider: ProviderInfo, model_id: str) -> str:
    """The id the server receives: litellm drops a leading ``<its provider>/`` before sending."""
    prefix = (custom_llm_provider_for(provider.provider_type) or "openai") + "/"
    return model_id[len(prefix) :] if model_id.startswith(prefix) else model_id


async def run_context_window(provider: ProviderInfo, model_id: str, model: str) -> tuple[int | None, str]:
    """The window a run compacts by when the server's answer matters; ``(None, "")`` means the table's.

    * The user's own ``model_token_limits`` entry always wins: nothing is looked up.
    * A model the built-in table sizes is looked up only on a ``custom`` (local) provider. The
      table gives the model's window, a local server usually runs a smaller one
      (``llama-server -c``), and a table name can match a local id by prefix (``glm-4.5-air``).
      The smaller of the two is used.
    * Every other model is looked up on any provider.
    """
    if user_model_token_limit(model) is not None:
        return None, ""
    known = known_model_token_limit(model)
    if known is not None and provider.provider_type != "custom":
        return None, ""
    window, source = await discover_context_window(provider, server_model_id(provider, model_id))
    if not window:
        return None, ""
    if known is not None and known < window:
        return known, "built-in table (smaller than the server's)"
    return window, source


def clear_cache() -> None:
    _cache.clear()
