"""
DISCOVER — turns the mandate's queries into candidate documents.
Minimal Phase-2 scope (Mission Order §5): query-per-string, no query
expansion/planning beyond what the CLI already put in the job payload.
"""
from __future__ import annotations

import logging

import psycopg

from providers.cost_guard import CostGuard
from providers.search import TavilySearch
from sources.provenance import load_allowlist
from worker.loop import ClaimedJob

logger = logging.getLogger("pilot100.discover")


def handle_discover(conn: psycopg.Connection, job: ClaimedJob, search: TavilySearch) -> dict:
    queries: list[str] = job.payload.get("queries") or []
    dimension_ids: list[int] = job.payload.get("dimension_ids") or []
    if not queries:
        raise ValueError("DISCOVER job payload missing 'queries'")

    guard = CostGuard(conn, job.run_id, job.job_id)
    total_cost = search.estimate_cost(len(queries))
    guard.check_before_call(total_cost)  # refuses before any query is sent if it would exceed the cap

    # Scope the search to the allow-list itself, not just the post-hoc
    # provenance check (23 Dec 2026, see providers/search.py) — a plain
    # web query rarely surfaces think-tank/journal domains unassisted.
    allowed_domains = list(load_allowlist().keys())

    inserted = 0
    skipped_existing = 0
    for q in queries:
        hits = search.search(q, include_domains=allowed_domains or None)
        for hit in hits:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO documents (run_id, source_url)
                    VALUES (%s, %s)
                    ON CONFLICT (run_id, source_url) DO NOTHING
                    RETURNING document_id;
                    """,
                    (job.run_id, hit.url),
                )
                row = cur.fetchone()
            if row is None:
                skipped_existing += 1
                continue
            document_id = row[0]
            inserted += 1
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO jobs (run_id, document_id, stage, payload)
                    VALUES (%s, %s, 'COLLECT', %s);
                    """,
                    (job.run_id, document_id, psycopg.types.json.Json({"dimension_ids": dimension_ids})),
                )
        conn.commit()

    guard.record_actual_cost(job.job_id, search.name, "search_query", total_cost)
    return {
        "queries_run": len(queries),
        "documents_discovered": inserted,
        "documents_already_known": skipped_existing,
        "_cost_usd": float(total_cost),
    }
