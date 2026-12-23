"""AUTHENTICATE — runs the full provenance check (domain + date consistency
+ cross-citation) before a document is allowed to feed any claim (Mission
Order §8). A document failing this is marked 'rejected', never silently
dropped from view."""
from __future__ import annotations

from datetime import date

import psycopg

from sources.provenance import run_provenance_check
from worker.loop import ClaimedJob


def handle_authenticate(conn: psycopg.Connection, job: ClaimedJob, allowlist_path: str = "sources/allowlist.yaml") -> dict:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT resolved_url, publication_date FROM documents WHERE document_id = %s",
            (job.document_id,),
        )
        resolved_url, publication_date = cur.fetchone()

    result = run_provenance_check(
        resolved_url=resolved_url,
        claimed_date=publication_date,
        retrieved_at=date.today(),
        cross_citation_found=False,  # Phase 2 minimal scope: not yet implemented; always False = "not checked", never fabricated as True
        allowlist_path=allowlist_path,
    )

    with conn.cursor() as cur:
        if result.passed:
            cur.execute(
                """
                UPDATE documents SET provenance_checked = true, provenance_notes = %s,
                       status = 'authenticated', updated_at = now()
                WHERE document_id = %s;
                """,
                (psycopg.types.json.Json({"notes": result.notes}), job.document_id),
            )
            cur.execute(
                "INSERT INTO jobs (run_id, document_id, stage, payload) VALUES (%s, %s, 'DEDUPLICATE', %s);",
                (job.run_id, job.document_id, psycopg.types.json.Json(job.payload)),
            )
        else:
            cur.execute(
                """
                UPDATE documents SET provenance_checked = true, provenance_notes = %s,
                       status = 'rejected', updated_at = now()
                WHERE document_id = %s;
                """,
                (psycopg.types.json.Json({"notes": result.notes}), job.document_id),
            )
    conn.commit()
    return {"passed": result.passed, "notes": result.notes}
