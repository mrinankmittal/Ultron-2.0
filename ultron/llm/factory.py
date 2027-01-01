"""Pick the configured provider."""

from __future__ import annotations

from ultron.config import Settings
from ultron.llm.base import LLMProvider


def build_provider(settings: Settings) -> LLMProvider | None:
    """``none`` → no model. ``cloud`` → OpenAI-compatible. ``auto`` / ``ollama`` → Ollama."""
    llm = settings.llm
    if llm.provider == "none":
        return None
    if llm.provider == "cloud":
        from ultron.llm.cloud_provider import CloudProvider

        return CloudProvider(
            llm.cloud_model,
            llm.base_url,
            llm.api_key.get_secret_value(),
            max_tokens=llm.max_reply_tokens,
            temperature=llm.temperature,
        )
    from ultron.llm.ollama_provider import OllamaProvider

    return OllamaProvider(
        llm.model,
        llm.host,
        think=llm.think,
        max_tokens=llm.max_reply_tokens,
        context_tokens=llm.context_tokens,
        keep_alive=llm.keep_alive,
        temperature=llm.temperature,
    )
