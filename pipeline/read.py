"""
READ — split collected content into passages and embed each one. One
ANALYSE job is enqueued per (passage, dimension) pair, never per document
or per mission — this is what makes every claim's traceability mechanical
rather than declarative: the ANALYSE call is already scoped to exactly one
passage before it starts, so there is nothing for the model to get wrong
about which passage produced its answer.
"""
from __future__ import annotations

import re
from pathlib import Path

import psycopg

from providers.cost_guard import CostGuard
from providers.embeddings import OpenAIEmbeddings
from worker.loop import ClaimedJob

MIN_PASSAGE_CHARS = 200
MAX_PASSAGE_CHARS = 2000


def split_into_passages(raw_text: str) -> list[str]:
    """Paragraph-based splitter with a floor/ceiling on size. A real
    boilerplate-aware splitter is a reasonable later upgrade; this is
    enough to produce real, distinct, addressable passages for Phase 2."""
    text = re.sub(r"<[^>]+>", " ", raw_text)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    passages: list[str] = []
    buf = ""
    for p in paragraphs:
        buf = f"{buf} {p}".strip() if buf else p
        if len(buf) >= MIN_PASSAGE_CHARS:
            passages.append(buf[:MAX_PASSAGE_CHARS])
            buf = ""
    if buf:
        passages.append(buf[:MAX_PASSAGE_CHARS])
    return passages or ([raw_text[:MAX_PASSAGE_CHARS]] if raw_text.strip() else [])


def handle_read(conn: psycopg.Connection, job: ClaimedJob, embeddings: OpenAIEmbeddings) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT raw_path, raw_text FROM documents WHERE document_id = %s", (job.document_id,))
        (raw_path, raw_text) = cur.fetchone()

    # Prefer the DB copy: COLLECT and ANALYSE are separate services with no
    # shared disk once deployed (e.g. two Railway services), so raw_path —
    # a local path written by COLLECT's own container — is not reliably
    # readable here. Fall back to disk only for the single-process/local
    # dev path, where raw_text may not have been backfilled.
    if raw_text is None:
        raw_text = Path(raw_path).read_text(encoding="utf-8")
    passages = split_into_passages(raw_text)

    guard = CostGuard(conn, job.run_id, job.job_id)
    total_cost = sum((embeddings.estimate_cost(p) for p in passages), start=__import__("decimal").Decimal("0"))
    guard.check_before_call(total_cost)

    dimensions: list[int] = job.payload.get("dimension_ids") or []
    passage_ids = []
    actual_cost_total = __import__("decimal").Decimal("0")
    with conn.cursor() as cur:
        for ordinal, text in enumerate(passages):
            emb = embeddings.embed(text)
            actual_cost_total += emb.cost_usd
            cur.execute(
                """
                INSERT INTO passages (document_id, ordinal, text, embedding)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (document_id, ordinal) DO UPDATE SET text = EXCLUDED.text
                RETURNING passage_id;
                """,
                (job.document_id, ordinal, text, emb.vector),
            )
            (passage_id,) = cur.fetchone()
            passage_ids.append(passage_id)

        cur.execute("UPDATE documents SET status = 'read', updated_at = now() WHERE document_id = %s;", (job.document_id,))

        n_analyse_jobs = 0
        for passage_id in passage_ids:
            for dim_id in dimensions:
                cur.execute(
                    """
                    INSERT INTO jobs (run_id, document_id, stage, payload)
                    VALUES (%s, %s, 'ANALYSE', %s);
                    """,
                    (job.run_id, job.document_id, psycopg.types.json.Json({"passage_id": str(passage_id), "dimension_id": dim_id})),
                )
                n_analyse_jobs += 1
    conn.commit()

    guard.record_actual_cost(job.job_id, embeddings.name, "embedding", actual_cost_total)
    return {
        "passages": len(passages),
        "analyse_jobs_created": n_analyse_jobs,
        "_cost_usd": float(actual_cost_total),
    }
