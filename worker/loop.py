"""
Postgres job-table worker loop, replacing Temporal (Mission Order §3/§4).

Resumability contract (acceptance criterion 3 — "survives at least one
forced interruption ... and resumes with no data loss and no duplicated
work"):

  - A job is claimed with `FOR UPDATE SKIP LOCKED` and a lease
    (lease_token + lease_expires_at), never by flipping status alone — two
    workers racing on the same row cannot both think they own it.
  - The handler's result is written and the job marked 'done' in the *same*
    database transaction. If the process is killed between claiming and
    committing, the row is left 'leased' with an expired lease and nothing
    else has been written — so reclaiming it and redoing the work is always
    safe (idempotent by construction, not by a bolted-on rerun command —
    LESSONS.md #7).
  - A handler must not have an external side effect (e.g. a paid API call)
    that isn't itself idempotent-safe to repeat; where that's unavoidable
    (a provider call costs money even if repeated), the cost guard still
    protects the budget, and the job result records enough to detect a
    stale duplicate on the next pass.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from typing import Callable

import psycopg

logger = logging.getLogger("pilot100.worker")

LEASE_SECONDS = 300  # a stage must finish (or renew) within 5 minutes or be reclaimed


@dataclass
class ClaimedJob:
    job_id: uuid.UUID
    run_id: uuid.UUID
    document_id: uuid.UUID | None
    stage: str
    attempt: int
    payload: dict
    lease_token: uuid.UUID


StageHandler = Callable[[psycopg.Connection, ClaimedJob], dict]


def claim_next_job(conn: psycopg.Connection, stages: tuple[str, ...]) -> ClaimedJob | None:
    """Atomically claim one queued-or-expired-lease job for one of the given
    stages. Returns None if nothing is available right now."""
    lease_token = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE jobs
            SET status = 'leased',
                lease_token = %s,
                lease_expires_at = now() + make_interval(secs => %s),
                attempt = attempt + 1,
                updated_at = now()
            WHERE job_id = (
                SELECT job_id FROM jobs
                WHERE stage = ANY(%s)
                  AND (
                        status = 'queued'
                        OR (status = 'leased' AND lease_expires_at < now())
                      )
                ORDER BY created_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            RETURNING job_id, run_id, document_id, stage, attempt, payload;
            """,
            (str(lease_token), LEASE_SECONDS, list(stages)),
        )
        row = cur.fetchone()
        if row is None:
            conn.commit()
            return None
        job_id, run_id, document_id, stage, attempt, payload = row
        conn.commit()
        return ClaimedJob(
            job_id=job_id,
            run_id=run_id,
            document_id=document_id,
            stage=stage,
            attempt=attempt,
            payload=payload or {},
            lease_token=lease_token,
        )


def complete_job(conn: psycopg.Connection, job: ClaimedJob, result: dict, cost_usd: float, duration_ms: int) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE jobs
            SET status = 'done', result = %s, cost_usd = %s, duration_ms = %s,
                lease_token = NULL, lease_expires_at = NULL, updated_at = now()
            WHERE job_id = %s AND lease_token = %s;
            """,
            (psycopg.types.json.Json(result), cost_usd, duration_ms, job.job_id, str(job.lease_token)),
        )
    conn.commit()


def fail_job(conn: psycopg.Connection, job: ClaimedJob, error: str, max_attempts: int = 5) -> None:
    status = "dead_letter" if job.attempt >= max_attempts else "queued"
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE jobs
            SET status = %s, error = %s, lease_token = NULL, lease_expires_at = NULL, updated_at = now()
            WHERE job_id = %s AND lease_token = %s;
            """,
            (status, error, job.job_id, str(job.lease_token)),
        )
    conn.commit()


def process_one(conn: psycopg.Connection, stages: tuple[str, ...], handlers: dict[str, StageHandler]) -> bool:
    """Claim and process exactly one job, if one is available. Returns
    False when the queue (for these stages) is currently empty — the
    signal both run_worker's poll loop and a bounded test/validation
    script use to know when to stop. Shared by both so a test run and a
    live run execute literally the same code path, not a parallel copy."""
    job = claim_next_job(conn, stages)
    if job is None:
        return False
    handler = handlers.get(job.stage)
    if handler is None:
        fail_job(conn, job, f"no handler registered for stage {job.stage}")
        return True
    started = time.monotonic()
    try:
        result = handler(conn, job)
        duration_ms = int((time.monotonic() - started) * 1000)
        complete_job(conn, job, result, cost_usd=result.pop("_cost_usd", 0.0), duration_ms=duration_ms)
    except Exception as exc:  # noqa: BLE001 — a failed stage is reported, never papered over
        logger.exception("job %s (stage=%s) failed", job.job_id, job.stage)
        # Real bug found in production 23 Dec 2026: when the handler's own
        # failed statement left this connection's transaction aborted
        # (Postgres: "current transaction is aborted, commands ignored
        # until end of transaction block"), fail_job()'s own UPDATE ran on
        # that same aborted transaction and failed too (InFailedSqlTransaction),
        # masking the real error and crashing the whole worker process
        # instead of just marking one job failed/dead_letter. A rollback()
        # is always safe here even when the handler's failure had nothing to
        # do with the database (rolling back a clean transaction is a no-op).
        conn.rollback()
        fail_job(conn, job, str(exc))
    return True


def drain_queue(conn: psycopg.Connection, stages: tuple[str, ...], handlers: dict[str, StageHandler], max_jobs: int = 10_000) -> int:
    """Process every currently-queued job for these stages, then return —
    no polling, no infinite loop. Used by validation scripts and tests
    against a finite, known job set; a live deployment uses run_worker
    instead, which keeps polling for new work."""
    processed = 0
    while processed < max_jobs and process_one(conn, stages, handlers):
        processed += 1
    return processed


def run_worker(conn: psycopg.Connection, stages: tuple[str, ...], handlers: dict[str, StageHandler], poll_seconds: float = 2.0) -> None:
    """Blocking loop. Run several of these (processes) for concurrency —
    SKIP LOCKED makes that safe. Ctrl-C / SIGKILL at any point is the
    forced-interruption test this loop is designed to survive."""
    logger.info("worker starting for stages=%s", stages)
    while True:
        if not process_one(conn, stages, handlers):
            time.sleep(poll_seconds)
