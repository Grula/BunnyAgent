"""analyze_image: an agent whose model can't see asks a vision model about an image.

The vision model is chosen once in Settings → General (the app settings ``vision_model``
and ``vision_model_provider``). The loop leaves this tool out for agents whose own model
can see images: they read the image directly.
"""

from __future__ import annotations

from typing import Any

import litellm
from sqlalchemy import select

from bunnyagent.core.agent.multimodal import image_file_to_block, is_image_path
from bunnyagent.core.agent.tools.path_utils import resolve_tool_path
from bunnyagent.core.agent.tools.registry import registry
from bunnyagent.core.database import AppSetting, async_session_factory

VISION_MODEL_KEY = "vision_model"
VISION_PROVIDER_KEY = "vision_model_provider"
_DEFAULT_QUESTION = (
    "Describe this image in detail: its layout, every piece of visible text, and anything that "
    "looks wrong, cut off or broken."
)
# A thinking model (deepseek-flash thinks by default) spends part of this on reasoning before
# it answers, so it is well above the length of the answer itself.
_MAX_ANSWER_TOKENS = 8000
_MAX_ERROR_CHARS = 400


async def vision_model_setting() -> tuple[str, str]:
    """``(model, provider)`` chosen in Settings, or ``("", "")`` when none is set."""
    async with async_session_factory() as session:
        rows = await session.execute(
            select(AppSetting).where(AppSetting.key.in_((VISION_MODEL_KEY, VISION_PROVIDER_KEY)))
        )
        values = {row.key: (row.value or "").strip() for row in rows.scalars().all()}
    return values.get(VISION_MODEL_KEY, ""), values.get(VISION_PROVIDER_KEY, "")


@registry.register(
    name="analyze_image",
    description=(
        "Ask a vision model about an image file (a screenshot, a diagram, a photo) when you can't see "
        "images yourself. Give the image's path and a specific question; the answer comes back as text. "
        "Uses the vision model chosen in Settings."
    ),
    parameters={
        "type": "object",
        "properties": {
            "image_path": {
                "type": "string",
                "description": "Path of the image, absolute or relative to the workspace (png, jpg, gif, webp).",
            },
            "question": {
                "type": "string",
                "description": (
                    "What you want to know, as specific as you can (e.g. 'Is the Save button visible and "
                    "enabled?'). Default: a detailed description including all visible text."
                ),
            },
        },
        "required": ["image_path"],
    },
    requires_permission=False,
    metadata={"source": "builtin", "category": "vision"},
)
async def analyze_image(image_path: str, question: str = "", context: Any = None) -> str:
    from bunnyagent.core.provider_store import get_provider, resolve_litellm_params, resolve_model_for_provider

    path, error = resolve_tool_path(image_path, context)
    if error:
        return error
    assert path is not None
    if not is_image_path(path):
        return f"Error: {image_path} is not an image file (png, jpg, gif, webp, ...)."

    model_id, provider_name = await vision_model_setting()
    if not model_id or not provider_name:
        return (
            "Error: no vision model is set, so images can't be analyzed. The user can choose one in "
            "Settings → General → Vision model."
        )
    provider = await get_provider(provider_name)
    if provider is None or not provider.enabled:
        return f"Error: the vision model's provider '{provider_name}' is missing or disabled (Settings → Providers)."

    block = image_file_to_block(path)
    if block is None:
        return f"Error: could not read or encode {image_path}."
    try:
        response = await litellm.acompletion(
            model=resolve_model_for_provider(provider, model_id),
            messages=[
                {"role": "user", "content": [{"type": "text", "text": question.strip() or _DEFAULT_QUESTION}, block]}
            ],
            max_tokens=_MAX_ANSWER_TOKENS,
            **(await resolve_litellm_params(provider)),
        )
    except Exception as exc:  # the provider's own error is the useful part
        return f"Error: the vision model {model_id} failed: {exc}"[:_MAX_ERROR_CHARS]

    answer = ""
    choices = getattr(response, "choices", None)  # a non-streaming call: a response, never a stream
    if choices:
        answer = (choices[0].message.content or "").strip()
    if not answer:
        return f"Error: the vision model {model_id} returned no answer."
    return f"[{model_id} looked at {path.name}]\n{answer}"
