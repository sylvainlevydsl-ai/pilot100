"""
One provider-switch interface behind Anthropic, OpenAI and Together AI
(Mission Order §4). Every call:
  1. states its parameters explicitly (model, effort/quality, max_tokens,
     temperature) — never a silent default (LESSONS.md #8);
  2. is wrapped by the cost guard (cost_guard.py), which refuses the call
     outright if it would push the run over its hard spend cap — the cap is
     enforced here, in code, before the call is made, not just monitored
     after the fact (Mission Order §6).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class CallParams:
    model: str
    max_tokens: int
    temperature: float = 0.0
    effort: str | None = None  # e.g. "high" — named explicitly, never implied


@dataclass(frozen=True)
class CallResult:
    text: str
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    provider: str
    call_kind: str = "completion"


class Provider(ABC):
    name: str

    @abstractmethod
    def estimate_cost(self, params: CallParams, prompt_tokens_estimate: int) -> Decimal:
        """Estimate cost in USD before the call is made, for the cost guard
        to check against the remaining budget."""

    @abstractmethod
    def complete(self, prompt: str, params: CallParams) -> CallResult:
        """Make the call. Must raise, never guess, on an API error — a
        failed call is reported as failed, not silently retried into a
        fabricated answer (Mission Order §8: no claim may be fabricated to
        fill a gap)."""
