"""
Embeddings — a separate small interface from providers/base.py's chat
Provider, since an embedding call has a different shape (text in, vector
out) and different pricing. OpenAI only for Phase 2 (text-embedding-3-small,
1536 dims, matching schema/schema.sql's `vector(1536)` column).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import httpx

_PRICE_PER_1M_TOKENS = Decimal("0.02")  # text-embedding-3-small


@dataclass(frozen=True)
class EmbeddingResult:
    vector: list[float]
    tokens: int
    cost_usd: Decimal


class OpenAIEmbeddings:
    name = "openai"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self._api_key = api_key
        self._client = client or httpx.Client(
            base_url="https://api.openai.com/v1",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30.0,
        )

    def estimate_cost(self, text: str) -> Decimal:
        approx_tokens = max(1, len(text) // 4)  # rough estimate pre-call; real count comes from the response
        return Decimal(approx_tokens) * _PRICE_PER_1M_TOKENS / Decimal(1_000_000)

    def embed(self, text: str, model: str = "text-embedding-3-small") -> EmbeddingResult:
        resp = self._client.post("/embeddings", json={"model": model, "input": text})
        resp.raise_for_status()
        data = resp.json()
        tokens = data["usage"]["total_tokens"]
        cost = Decimal(tokens) * _PRICE_PER_1M_TOKENS / Decimal(1_000_000)
        return EmbeddingResult(vector=data["data"][0]["embedding"], tokens=tokens, cost_usd=cost)
