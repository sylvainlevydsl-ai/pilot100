"""
Chains the six Phase-2 stages end to end via the job table — this is the
piece the prior Phase 1 skeleton was missing (jobs could be claimed and
completed, but nothing created the *next* stage's job; each pipeline
module now does that itself, and this runner just runs the right handler
for each stage).

Consolidated into two services (Mission Order §3: "two or three services
... not twelve"), not six:
  - the COLLECT service: DISCOVER, COLLECT, AUTHENTICATE, DEDUPLICATE
    (I/O-bound: search, fetch, robots.txt, hashing)
  - the ANALYSE service: READ, ANALYSE (ANALYSE/ARCHITECT/SYNTHESIZE
    consolidation point named in §3 — READ's embeddings feed ANALYSE
    directly, so they share a process here)
Run both (two processes, or two terminals) for a live pipeline.
"""
from __future__ import annotations

from pathlib import Path

import httpx
import psycopg

from config.settings import Settings
from pipeline.authenticate import handle_authenticate
from pipeline.analyse import handle_analyse
from pipeline.collect import handle_collect
from pipeline.deduplicate import handle_deduplicate
from pipeline.discover import handle_discover
from pipeline.read import handle_read
from providers.embeddings import OpenAIEmbeddings
from providers.search import TavilySearch
from worker.loop import ClaimedJob, run_worker


def run_collect_service(settings: Settings, http_client: httpx.Client | None = None) -> None:
    conn = psycopg.connect(settings.pilot100_db_dsn)
    client = http_client or httpx.Client(follow_redirects=True, timeout=30.0)
    search = TavilySearch(settings.search_api_key.get_secret_value() if settings.search_api_key else "")

    def _discover(c, job: ClaimedJob) -> dict:
        return handle_discover(c, job, search)

    def _collect(c, job: ClaimedJob) -> dict:
        return handle_collect(c, job, client, settings.storage_root)

    def _authenticate(c, job: ClaimedJob) -> dict:
        return handle_authenticate(c, job)

    def _deduplicate(c, job: ClaimedJob) -> dict:
        return handle_deduplicate(c, job)

    run_worker(
        conn,
        stages=("DISCOVER", "COLLECT", "AUTHENTICATE", "DEDUPLICATE"),
        handlers={
            "DISCOVER": _discover,
            "COLLECT": _collect,
            "AUTHENTICATE": _authenticate,
            "DEDUPLICATE": _deduplicate,
        },
    )


def run_analyse_service(settings: Settings) -> None:
    conn = psycopg.connect(settings.pilot100_db_dsn)
    embeddings = OpenAIEmbeddings(settings.openai_api_key.get_secret_value() if settings.openai_api_key else "")

    def _read(c, job: ClaimedJob) -> dict:
        return handle_read(c, job, embeddings)

    def _analyse(c, job: ClaimedJob) -> dict:
        return handle_analyse(c, job, settings)

    run_worker(conn, stages=("READ", "ANALYSE"), handlers={"READ": _read, "ANALYSE": _analyse})


if __name__ == "__main__":
    import sys

    from config.settings import load_settings

    which = sys.argv[1] if len(sys.argv) > 1 else ""
    s = load_settings()
    if which == "collect":
        run_collect_service(s)
    elif which == "analyse":
        run_analyse_service(s)
    else:
        print("usage: python -m worker.runner [collect|analyse]")
        sys.exit(1)
