"""
Costed search API behind its own small interface (Mission Order §4: "one
named, costed search API plus a documented source allow-list"). Tavily is
the named provider (chosen and recorded in memory 18 Dec 2026).

Every query goes through the cost guard before it is sent — search calls
cost money too (§6: "Search-API calls: budgeted under USD 0.01 per query"),
so they are not exempt from the hard cap just because they're cheap.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import httpx

TAVILY_COST_PER_QUERY_USD = Decimal("0.008")  # confirmed against Tavily's published pricing (prior build's research, kept here as the documented figure to re-verify if it changes)


@dataclass(frozen=True)
class SearchHit:
    url: str
    title: str
    snippet: str


class TavilySearch:
    name = "search:tavily"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self._api_key = api_key
        # Accepting an injected client is what makes this testable without
        # a live network call — see scripts/validate_phase2_local.py.
        self._client = client or httpx.Client(base_url="https://api.tavily.com", timeout=30.0)

    def estimate_cost(self, n_queries: int = 1) -> Decimal:
        return TAVILY_COST_PER_QUERY_USD * n_queries

    def search(
        self,
        query: str,
        max_results: int = 10,
        include_domains: list[str] | None = None,
    ) -> list[SearchHit]:
        payload = {"api_key": self._api_key, "query": query, "max_results": max_results}
        if include_domains:
            # Scopes the search itself to the allow-list (Tavily's own
            # `include_domains` param) rather than relying only on the
            # post-hoc provenance check to reject everything else — found
            # 23 Dec 2026, first real run: an unscoped query returned 10/10
            # hits outside the allow-list and 0 usable documents.
            payload["include_domains"] = include_domains
        resp = self._client.post("/search", json=payload)
        resp.raise_for_status()
        data = resp.json()
        return [
            SearchHit(url=r["url"], title=r.get("title", ""), snippet=r.get("content", ""))
            for r in data.get("results", [])
        ]
