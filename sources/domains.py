"""
Single shared domain-parsing instance for the whole pipeline.

tldextract's default instance does a LIVE HTTP fetch to publicsuffix.org to
refresh its suffix list the first time it runs, then caches the result.
That makes domain-matching (used to decide whether a document stays inside
the allow-list — Mission Order §8) depend on network access to a third
host, and non-deterministic across environments: it silently fails closed
in a network-restricted environment (discovered in Phase 2 local
validation, 23 Dec 2026 — the live fetch to publicsuffix.org was blocked by
this sandbox's egress allowlist) and could silently change behaviour in
production if the live list updates between two runs of the same mandate.

Pinned to the bundled snapshot (`suffix_list_urls=()`) instead: same
answer every time, no third-party network dependency for a decision this
security-sensitive.
"""
from __future__ import annotations

import tldextract

_EXTRACT = tldextract.TLDExtract(suffix_list_urls=())


def registered_domain(url: str) -> str:
    ext = _EXTRACT(url)
    return f"{ext.domain}.{ext.suffix}" if ext.suffix else ext.domain
