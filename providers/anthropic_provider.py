from __future__ import annotations

from decimal import Decimal

from .base import CallParams, CallResult, Provider

# USD per 1M tokens — update when pricing changes; kept explicit and
# centralised rather than buried in a call site.
_PRICING = {
    "claude-sonnet-5": {"in": Decimal("3.00"), "out": Decimal("15.00")},
    "claude-opus-5.6": {"in": Decimal("15.00"), "out": Decimal("75.00")},
    "claude-haiku-5.5": {"in": Decimal("0.80"), "out": Decimal("4.00")},
}


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, api_key: str, http_client=None):
        import anthropic  # local import: don't require the SDK unless this provider is used

        # http_client is accepted purely so tests/validation can inject a
        # mocked transport (see scripts/validate_phase2_local.py) — never
        # set in a real run, where the SDK manages its own client.
        kwargs = {"api_key": api_key}
        if http_client is not None:
            kwargs["http_client"] = http_client
        self._client = anthropic.Anthropic(**kwargs)

    def estimate_cost(self, params: CallParams, prompt_tokens_estimate: int) -> Decimal:
        price = _PRICING.get(params.model, {"in": Decimal("3.00"), "out": Decimal("15.00")})
        return (
            Decimal(prompt_tokens_estimate) * price["in"] / Decimal(1_000_000)
            + Decimal(params.max_tokens) * price["out"] / Decimal(1_000_000)
        )

    def complete(self, prompt: str, params: CallParams) -> CallResult:
        kwargs = dict(
            model=params.model,
            max_tokens=params.max_tokens,
            temperature=params.temperature,
            messages=[{"role": "user", "content": prompt}],
        )
        if params.effort:
            kwargs["extra_body"] = {"reasoning_effort": params.effort}  # explicit, never implied

        resp = self._client.messages.create(**kwargs)
        price = _PRICING.get(params.model, {"in": Decimal("3.00"), "out": Decimal("15.00")})
        cost = (
            Decimal(resp.usage.input_tokens) * price["in"] / Decimal(1_000_000)
            + Decimal(resp.usage.output_tokens) * price["out"] / Decimal(1_000_000)
        )
        return CallResult(
            text=resp.content[0].text,
            tokens_in=resp.usage.input_tokens,
            tokens_out=resp.usage.output_tokens,
            cost_usd=cost,
            provider=self.name,
        )
