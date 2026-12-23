from __future__ import annotations

import inspect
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
        self._anthropic_module = anthropic
        self._warned_no_temperature = False
        self._warned_no_reasoning_effort = False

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
            messages=[{"role": "user", "content": prompt}],
        )
        # `temperature` was dropped from messages.create()'s signature in the
        # installed SDK (anthropic 2.25.0, found 23 Dec 2026 in the first
        # real Railway run — TypeError: unexpected keyword argument
        # 'temperature'). Rather than silently drop the setting forever or
        # hard-fail on every future SDK, detect support at call time: pass
        # it when the installed client still accepts it, otherwise log once
        # per process that it was not applied (LESSONS.md #8: a dropped
        # setting must be visible, never silent).
        if "temperature" in inspect.signature(self._client.messages.create).parameters:
            kwargs["temperature"] = params.temperature
        elif not self._warned_no_temperature:
            import logging

            logging.getLogger("pilot100.anthropic_provider").warning(
                "installed anthropic SDK's messages.create() has no 'temperature' "
                "parameter — params.temperature=%s was NOT applied to this or any "
                "later call in this process.",
                params.temperature,
            )
            self._warned_no_temperature = True
        if params.effort:
            kwargs["extra_body"] = {"reasoning_effort": params.effort}  # explicit, never implied

        try:
            resp = self._client.messages.create(**kwargs)
        except self._anthropic_module.BadRequestError as e:
            # Second real-world API change found 23 Dec 2026, right after the
            # temperature one above: the installed SDK's messages.create()
            # still *accepts* extra_body={"reasoning_effort": ...} at the
            # Python level (no TypeError), but the server now rejects it with
            # a genuine 400 invalid_request_error ("reasoning_effort: Extra
            # inputs are not permitted") — the field itself was dropped from
            # the API, replaced by a structured `thinking` config with a
            # numeric token budget, which is not an equivalent setting (a
            # qualitative "high"/"medium"/"low" effort level isn't the same
            # knob as a token budget) and must not be guessed silently
            # (LESSONS.md #8). So: drop reasoning_effort and retry once,
            # logging a visible one-time warning rather than failing the job
            # or silently guessing a budget_tokens value.
            if "reasoning_effort" in str(e) and "extra_body" in kwargs:
                if not self._warned_no_reasoning_effort:
                    import logging

                    logging.getLogger("pilot100.anthropic_provider").warning(
                        "installed anthropic API rejects reasoning_effort "
                        "(params.effort=%s) — NOT applied to this or any later "
                        "call in this process; the replacement `thinking` "
                        "config needs a numeric token budget, not an effort "
                        "level, and was not guessed.",
                        params.effort,
                    )
                    self._warned_no_reasoning_effort = True
                kwargs.pop("extra_body")
                resp = self._client.messages.create(**kwargs)
            else:
                raise
        price = _PRICING.get(params.model, {"in": Decimal("3.00"), "out": Decimal("15.00")})
        cost = (
            Decimal(resp.usage.input_tokens) * price["in"] / Decimal(1_000_000)
            + Decimal(resp.usage.output_tokens) * price["out"] / Decimal(1_000_000)
        )
        # Third real-world API/SDK behaviour found 23 Dec 2026, during the
        # full 20-dimension production run: resp.content[0] is not always
        # the text block. Some responses interleave a ThinkingBlock (no
        # `.text` attribute) before the final TextBlock — observed even
        # though this provider no longer sends reasoning_effort/thinking
        # params (2 ANALYSE jobs dead-lettered in production with
        # "'ThinkingBlock' object has no attribute 'text'" before this fix).
        # Indexing [0] assumed a fixed, single-block shape that the API does
        # not guarantee. Fix: scan all content blocks and take the first one
        # that actually has a `.text` attribute, instead of assuming
        # position 0 — fail loudly (clear error) if none is found, rather
        # than silently returning something wrong.
        text_block = next((block for block in resp.content if hasattr(block, "text")), None)
        if text_block is None:
            raise ValueError(
                f"Anthropic response had no text-bearing content block; "
                f"block types were: {[type(b).__name__ for b in resp.content]}"
            )
        return CallResult(
            text=text_block.text,
            tokens_in=resp.usage.input_tokens,
            tokens_out=resp.usage.output_tokens,
            cost_usd=cost,
            provider=self.name,
        )
