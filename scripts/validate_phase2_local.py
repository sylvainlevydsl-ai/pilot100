"""
Phase 2 local validation — runs the REAL pipeline code against a REAL local
Postgres+pgvector database, with every external network call intercepted
at the HTTP-transport boundary (Tavily, the fetched pages + robots.txt,
OpenAI embeddings, Anthropic completions). This is "tested with
simulation", not "tested against real services" — see docs/HANDOVER.md's
status key for why that distinction matters and what each one does and
does not prove.

Run: PILOT100_DB_DSN=... python scripts/validate_phase2_local.py
"""
from __future__ import annotations

import json
import os
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
import psycopg

os.environ.setdefault("PILOT100_HARD_SPEND_CAP_USD", "50.00")
os.environ.setdefault("PILOT100_WARN_SPEND_CAP_USD", "40.00")
os.environ.setdefault("PILOT100_RUN_NAME", "validate-phase2")
os.environ.setdefault("PILOT100_STORAGE_ROOT", "/tmp/pilot100-validate-data")
os.environ.setdefault("PILOT100_DB_DSN", "postgresql://pilot100:test@localhost:5432/pilot100_validate")

from config.settings import load_settings  # noqa: E402
from pipeline.analyse import handle_analyse  # noqa: E402
from pipeline.authenticate import handle_authenticate  # noqa: E402
from pipeline.collect import handle_collect  # noqa: E402
from pipeline.deduplicate import handle_deduplicate  # noqa: E402
from pipeline.discover import handle_discover  # noqa: E402
from pipeline.read import handle_read  # noqa: E402
from providers.base import CallResult  # noqa: E402
from providers.embeddings import OpenAIEmbeddings  # noqa: E402
from providers.search import TavilySearch  # noqa: E402
from worker.loop import drain_queue  # noqa: E402

FAKE_EMBEDDING = [0.01] * 1536

PASS = []
FAIL = []


def check(name: str, condition: bool, detail: str = ""):
    (PASS if condition else FAIL).append(f"{name}: {detail}")
    print(("PASS" if condition else "FAIL"), "-", name, ("-", detail) if detail else "")


# ---------------------------------------------------------------------
# Fake allow-list for this test ONLY (the real sources/allowlist.yaml
# stays empty per its own header — the real Pilot 100 subject is not
# named yet). Written to a temp file and passed explicitly everywhere a
# stage reads an allow-list, never to the committed file.
# ---------------------------------------------------------------------
TEST_ALLOWLIST_PATH = "/tmp/pilot100-validate-allowlist.yaml"
Path(TEST_ALLOWLIST_PATH).write_text(
    """
domains:
  - domain: example.com
    reason: "test fixture"
    robots_txt_checked: true
  - domain: allowed-after-redirect.com
    reason: "test fixture — target of an intentional redirect"
    robots_txt_checked: true
"""
)


# ---------------------------------------------------------------------
# Mocked HTTP transport for the general fetch client (robots.txt + pages)
# ---------------------------------------------------------------------
def general_handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.endswith("/robots.txt"):
        return httpx.Response(200, text="User-agent: *\nAllow: /\n")
    if "redirect-me" in url:
        return httpx.Response(307, headers={"location": "https://allowed-after-redirect.com/final"})
    if "redirect-off-allowlist" in url:
        return httpx.Response(307, headers={"location": "https://not-on-any-allowlist.com/final"})
    if "disallowed-site" in url:
        # robots.txt for THIS host should disallow — handled by a per-host branch below
        return httpx.Response(200, text="<html><body>Secret page</body></html>")
    return httpx.Response(200, text=f"<html><body><p>{'Real content about the mandate. ' * 40}</p>"
                                     f"<p>{'A second paragraph with different detail. ' * 40}</p></body></html>")


def general_handler_with_robots_block(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.endswith("/robots.txt") and "disallowed-site" in url:
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
    return general_handler(request)


def tavily_handler(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/search"
    return httpx.Response(
        200,
        json={
            "results": [
                {"url": "https://example.com/a", "title": "A", "content": "..."},
                {"url": "https://example.com/redirect-me", "title": "B", "content": "..."},
                {"url": "https://disallowed-site.net/secret", "title": "C", "content": "..."},
                {"url": "https://example.com/redirect-off-allowlist", "title": "D", "content": "..."},
            ]
        },
    )


def openai_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"data": [{"embedding": FAKE_EMBEDDING}], "usage": {"total_tokens": 42}})


class FakeAnthropicMessages:
    def create(self, **kwargs):
        class Usage:
            input_tokens = 150
            output_tokens = 20

        class Content:
            text = "The passage supports a claim about the mandate's subject."

        class Resp:
            usage = Usage()
            content = [Content()]

        return Resp()


class FakeAnthropicClient:
    def __init__(self):
        self.messages = FakeAnthropicMessages()


def main():
    settings = load_settings()

    # Schema is applied separately (as a superuser, since CREATE EXTENSION
    # vector needs one) — see docs/HANDOVER.md for the exact bootstrap
    # commands used. This script truncates for a clean slate instead of
    # creating the database itself.
    conn = psycopg.connect(settings.pilot100_db_dsn)
    with conn.cursor() as cur:
        cur.execute(
            "TRUNCATE claims, passages, document_content_changes, cost_log, jobs, documents, dimensions, runs CASCADE;"
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO runs (run_name, mandate_text, hard_spend_cap_usd, warn_spend_cap_usd) "
            "VALUES (%s, %s, %s, %s) RETURNING run_id;",
            (settings.run_name, "validation mandate", settings.hard_spend_cap_usd, settings.warn_spend_cap_usd),
        )
        (run_id,) = cur.fetchone()
        cur.execute("INSERT INTO dimensions (name, description) VALUES ('test-dimension', 'a test dimension') RETURNING dimension_id;")
        (dim_id,) = cur.fetchone()
        cur.execute(
            "INSERT INTO jobs (run_id, stage, payload) VALUES (%s, 'DISCOVER', %s);",
            (run_id, psycopg.types.json.Json({"queries": ["test query"], "dimension_ids": [dim_id]})),
        )
    conn.commit()

    search = TavilySearch("fake-key", client=httpx.Client(transport=httpx.MockTransport(tavily_handler), base_url="https://api.tavily.com"))
    http_client = httpx.Client(transport=httpx.MockTransport(general_handler_with_robots_block), follow_redirects=True)
    embeddings = OpenAIEmbeddings(
        "fake-key",
        client=httpx.Client(transport=httpx.MockTransport(openai_handler), base_url="https://api.openai.com/v1"),
    )

    def _discover(c, job):
        return handle_discover(c, job, search)

    def _collect(c, job):
        return handle_collect(c, job, http_client, Path("/tmp/pilot100-validate-data"), allowlist_path=TEST_ALLOWLIST_PATH)

    def _authenticate(c, job):
        return handle_authenticate(c, job, allowlist_path=TEST_ALLOWLIST_PATH)

    def _deduplicate(c, job):
        return handle_deduplicate(c, job)

    n1 = drain_queue(conn, ("DISCOVER", "COLLECT", "AUTHENTICATE", "DEDUPLICATE"),
                      {"DISCOVER": _discover, "COLLECT": _collect, "AUTHENTICATE": _authenticate, "DEDUPLICATE": _deduplicate})
    print(f"\ncollect-service jobs processed: {n1}\n")

    with conn.cursor() as cur:
        cur.execute("SELECT source_url, status, resolved_url, provenance_notes FROM documents WHERE run_id = %s ORDER BY source_url;", (run_id,))
        docs = cur.fetchall()
    for url, status, resolved, notes in docs:
        print(f"  {url} -> status={status} resolved={resolved} notes={notes}")

    doc_by_url = {d[0]: d for d in docs}
    check("discover found all 4 hits", len(docs) == 4, f"got {len(docs)}")
    check("normal doc reached deduplicated", doc_by_url["https://example.com/a"][1] == "deduplicated")
    check("redirect to allowed domain survives", doc_by_url["https://example.com/redirect-me"][1] == "deduplicated",
          doc_by_url["https://example.com/redirect-me"][2])
    check("robots-disallowed doc rejected", doc_by_url["https://disallowed-site.net/secret"][1] == "rejected")
    check("redirect off allow-list rejected", doc_by_url["https://example.com/redirect-off-allowlist"][1] == "rejected")

    # --- ANALYSE service, with a monkeypatched Anthropic SDK client ---
    import providers.anthropic_provider as ap

    real_anthropic_provider_init = ap.AnthropicProvider.__init__

    def fake_init(self, api_key, http_client=None):
        self.name = "anthropic"
        self._client = FakeAnthropicClient()

    ap.AnthropicProvider.__init__ = fake_init
    from providers.anthropic_provider import AnthropicProvider

    fake_provider = AnthropicProvider("fake-key")

    def _read(c, job):
        return handle_read(c, job, embeddings)

    def _analyse(c, job):
        return handle_analyse(c, job, settings, provider=fake_provider)

    n2 = drain_queue(conn, ("READ", "ANALYSE"), {"READ": _read, "ANALYSE": _analyse})
    print(f"\nanalyse-service jobs processed: {n2}\n")
    ap.AnthropicProvider.__init__ = real_anthropic_provider_init

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM passages;")
        (n_passages,) = cur.fetchone()
        cur.execute("SELECT count(*) FROM claims;")
        (n_claims,) = cur.fetchone()
        cur.execute("SELECT count(*) FROM claims c JOIN passages p ON p.passage_id = c.passage_id WHERE p.document_id = c.document_id;")
        (n_claims_traceable,) = cur.fetchone()
        cur.execute("SELECT provider, call_kind, count(*), sum(cost_usd) FROM cost_log GROUP BY provider, call_kind ORDER BY provider;")
        cost_rows = cur.fetchall()

    check("passages created", n_passages > 0, str(n_passages))
    check("claims created", n_claims > 0, str(n_claims))
    check("every claim's passage belongs to its own claimed document (traceability)", n_claims == n_claims_traceable)
    check("cost_log has rows for search/embedding/completion", len(cost_rows) >= 2, str(cost_rows))

    # --- Hard cap: force spend to the ceiling, confirm the next call is refused ---
    with conn.cursor() as cur:
        cur.execute("UPDATE runs SET hard_spend_cap_usd = 0.000001, warn_spend_cap_usd = 0.0000005 WHERE run_id = %s;", (run_id,))
    conn.commit()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO jobs (run_id, stage, payload) VALUES (%s, 'DISCOVER', %s) RETURNING job_id;",
            (run_id, psycopg.types.json.Json({"queries": ["another query"], "dimension_ids": [dim_id]})),
        )
    conn.commit()
    n3 = drain_queue(conn, ("DISCOVER",), {"DISCOVER": _discover})
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM runs WHERE run_id = %s;", (run_id,))
        (run_status,) = cur.fetchone()
        cur.execute("SELECT status, error FROM jobs WHERE run_id = %s AND stage = 'DISCOVER' ORDER BY created_at DESC LIMIT 1;", (run_id,))
        job_status, job_error = cur.fetchone()
    check("run paused by hard cap", run_status == "paused_cap", run_status)
    check("over-cap job marked failed/dead_letter with cap error", "exceed" in (job_error or ""), job_error)

    print("\n--- SUMMARY ---")
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILURES:")
        for f in FAIL:
            print(" -", f)
        sys.exit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()
