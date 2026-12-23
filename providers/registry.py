"""The single switch point: pick a provider by name, never scatter
provider-specific branching through the pipeline code."""
from __future__ import annotations

from config.settings import Settings
from .base import Provider


def get_provider(name: str, settings: Settings) -> Provider:
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider

        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY not set")
        return AnthropicProvider(settings.anthropic_api_key.get_secret_value())

    if name == "openai":
        from .openai_provider import OpenAIProvider

        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY not set")
        return OpenAIProvider(settings.openai_api_key.get_secret_value())

    if name == "together":
        from .together_provider import TogetherProvider

        if not settings.together_api_key:
            raise RuntimeError("TOGETHER_API_KEY not set")
        return TogetherProvider(settings.together_api_key.get_secret_value())

    raise ValueError(f"unknown provider: {name!r}")
