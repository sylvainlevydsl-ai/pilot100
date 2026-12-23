"""
Provenance check (Mission Order §8): must run before any document feeds an
analytical claim. Three checks, each one explicit and logged — never a
single opaque "trust score".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import tldextract
import yaml


@dataclass
class ProvenanceResult:
    domain_allowed: bool
    date_consistent: bool | None  # None = could not be checked (e.g. no date found)
    cross_citation_checked: bool
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        # A missing date-consistency check does not fail the document (not
        # every page carries a clean publication date); an unlisted domain
        # or a caught redirect-off-allowlist always does.
        return self.domain_allowed and (self.date_consistent is not False)


def load_allowlist(path: str = "sources/allowlist.yaml") -> dict[str, dict]:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {"domains": []}
    return {entry["domain"]: entry for entry in data.get("domains", [])}


def registered_domain(url: str) -> str:
    ext = tldextract.extract(url)
    return f"{ext.domain}.{ext.suffix}"


def check_domain(resolved_url: str, allowlist: dict[str, dict]) -> tuple[bool, list[str]]:
    """Checked against the FINAL resolved URL, after redirects — a domain
    allowed before a redirect is not good enough (LESSONS.md #5)."""
    domain = registered_domain(resolved_url)
    entry = allowlist.get(domain)
    if entry is None:
        return False, [f"{domain} is not in the allow-list (checked post-redirect)"]
    if not entry.get("robots_txt_checked"):
        return False, [f"{domain} is listed but robots_txt_checked is not true"]
    return True, []


def check_date_consistency(claimed_date: date | None, retrieved_at: date) -> bool | None:
    if claimed_date is None:
        return None
    # A publication date in the future, or implausibly old for the subject,
    # is a red flag worth a human look rather than a silent pass.
    return claimed_date <= retrieved_at


def run_provenance_check(
    resolved_url: str,
    claimed_date: date | None,
    retrieved_at: date,
    cross_citation_found: bool,
    allowlist_path: str = "sources/allowlist.yaml",
) -> ProvenanceResult:
    allowlist = load_allowlist(allowlist_path)
    domain_ok, notes = check_domain(resolved_url, allowlist)
    date_ok = check_date_consistency(claimed_date, retrieved_at)
    if date_ok is False:
        notes.append(f"publication date {claimed_date} is inconsistent with retrieval date {retrieved_at}")
    return ProvenanceResult(
        domain_allowed=domain_ok,
        date_consistent=date_ok,
        cross_citation_checked=cross_citation_found,
        notes=notes,
    )
