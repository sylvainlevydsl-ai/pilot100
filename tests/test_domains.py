"""
Regression test for a real bug found during Phase 2 local validation (23
Dec 2026): tldextract's default instance does a live HTTP fetch to
publicsuffix.org on first use, which this sandbox's network allowlist
blocked outright, and which would make allow-list matching
non-deterministic across environments even where the fetch succeeds.
sources/domains.py pins a no-fetch instance instead — this test fails loud
if that ever regresses back to a network-dependent extractor.
"""
from __future__ import annotations

from sources.domains import registered_domain


def test_registered_domain_no_network_dependency():
    # If this call tried to hit the network, it would either hang or raise
    # in a sandboxed environment — the test passing at all is part of what
    # it's checking, not just the returned value.
    assert registered_domain("https://sub.example.com/path") == "example.com"
    assert registered_domain("https://example.co.uk/path") == "example.co.uk"


def test_registered_domain_stable_for_reserved_tlds():
    # ".example" is RFC 2606 reserved-for-documentation, never delegated in
    # the real public suffix list — tldextract correctly does NOT treat it
    # as a valid suffix. Pipeline code must not assume every hostname
    # parses into a non-empty suffix.
    result = registered_domain("https://sub.example/path")
    assert result  # must not crash or return an empty string
