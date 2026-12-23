from __future__ import annotations

from decimal import Decimal

from .base import CallParams, CallResult, Provider


class TogetherProvider(Provider):
    """Stub for Phase 1 — see openai_provider.py docstring: same status."""

    name = "together"

    def __init__(self, api_key: str):
        self._api_key = api_key

    def estimate_cost(self, params: CallParams, prompt_tokens_estimate: int) -> Decimal:
        raise NotImplementedError("Phase 2: real Together AI pricing + call")

    def complete(self, prompt: str, params: CallParams) -> CallResult:
        raise NotImplementedError("Phase 2: real Together AI pricing + call")
