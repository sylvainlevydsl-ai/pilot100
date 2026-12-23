"""DEDUPLICATE — a document whose normalized content hash matches another
already-processed document in the same run is not re-read/re-analysed
(saves cost, avoids double-counting claims). This is distinct from the
COLLECT-stage document_content_changes logging (that's the *same* document
URL changing over time; this is *two different* URLs/documents turning out
to carry the same content)."""
from __future__ import annotations

import psycopg

from worker.loop import ClaimedJob


def handle_deduplicate(conn: psycopg.Connection, job: ClaimedJob) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT content_hash FROM documents WHERE document_id = %s", (job.document_id,))
        (content_hash,) = cur.fetchone()

        cur.execute(
            """
            SELECT document_id FROM documents
            WHERE run_id = %s AND content_hash = %s AND document_id != %s
              AND status IN ('read', 'analysed')
            ORDER BY created_at LIMIT 1;
            """,
            (job.run_id, content_hash, job.document_id),
        )
        existing = cur.fetchone()

        if existing is not None:
            cur.execute(
                "UPDATE documents SET status = 'rejected', provenance_notes = %s, updated_at = now() WHERE document_id = %s;",
                (psycopg.types.json.Json({"rejected_reason": f"duplicate_of:{existing[0]}"}), job.document_id),
            )
            conn.commit()
            return {"duplicate_of": str(existing[0])}

        cur.execute(
            "UPDATE documents SET status = 'deduplicated', updated_at = now() WHERE document_id = %s;",
            (job.document_id,),
        )
        cur.execute(
            "INSERT INTO jobs (run_id, document_id, stage, payload) VALUES (%s, %s, 'READ', %s);",
            (job.run_id, job.document_id, psycopg.types.json.Json(job.payload)),
        )
    conn.commit()
    return {"duplicate": False}
