from __future__ import annotations

from decimal import Decimal

from .base import CallParams, CallResult, Provider


class OpenAIProvider(Provider):
    """Stub for Phase 1 — wired into the provider-switch interface and the
    cost guard, but the real API call is a Phase 2 deliverable (Mission
    Order §5: 'DISCOVER, COLLECT, READ, ANALYSE working end to end on real
    documents' belongs to Phase 2, not Phase 1's schema/skeleton/security
    scope)."""

    name = "openai"

    def __init__(self, api_key: str):
        self._api_key = api_key  # stored only in memory, never logged

    def estimate_cost(self, params: CallParams, prompt_tokens_estimate: int) -> Decimal:
        raise NotImplementedError("Phase 2: real OpenAI pricing + call")

    def complete(self, prompt: str, params: CallParams) -> CallResult:
        raise NotImplementedError("Phase 2: real OpenAI pricing + call")
