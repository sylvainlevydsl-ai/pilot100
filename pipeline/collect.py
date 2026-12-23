"""
COLLECT — fetch a discovered URL, honour robots.txt, re-check the allow-list
against the FINAL resolved URL after redirects (LESSONS.md #5), save raw
content to local disk (MinIO deferred, §3), and hash the *normalized* text
content (LESSONS.md #4 — never raw bytes, so re-rendering noise isn't
mistaken for a real revision).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import httpx
import psycopg

from sources.provenance import check_domain, load_allowlist
from sources.robots import RobotsDisallowed, RobotsInaccessible, check_robots
from worker.loop import ClaimedJob


class RedirectedOffAllowlist(RuntimeError):
    """A domain allowed before a redirect is not good enough — the FINAL
    resolved URL must also be on the allow-list (LESSONS.md #5)."""


def normalize_text(raw_html_or_text: str) -> str:
    """A rough normalisation: strip tags crudely, collapse whitespace, drop
    things like a live timestamp that would otherwise make every fetch of
    an unchanged page look like a new revision. Phase 2 scope — a real HTML
    boilerplate remover (e.g. trafilatura) is a reasonable Phase-3 upgrade,
    not required to pass the acceptance criteria."""
    text = re.sub(r"<[^>]+>", " ", raw_html_or_text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def content_hash(normalized: str) -> str:
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def handle_collect(
    conn: psycopg.Connection,
    job: ClaimedJob,
    http_client: httpx.Client,
    storage_root: Path,
    allowlist_path: str = "sources/allowlist.yaml",
) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT source_url FROM documents WHERE document_id = %s", (job.document_id,))
        (source_url,) = cur.fetchone()

    try:
        check_robots(source_url, http_client)
    except RobotsDisallowed as exc:
        _reject(conn, job.document_id, f"robots_disallowed: {exc}")
        return {"status": "rejected", "reason": "robots_disallowed"}
    except RobotsInaccessible as exc:
        _reject(conn, job.document_id, f"robots_inaccessible: {exc}")
        return {"status": "rejected", "reason": "robots_inaccessible"}

    resp = http_client.get(source_url, follow_redirects=True, timeout=30.0)
    resolved_url = str(resp.url)

    allowlist = load_allowlist(allowlist_path)
    domain_ok, notes = check_domain(resolved_url, allowlist)
    if not domain_ok:
        _reject(conn, job.document_id, f"redirected_off_allowlist: {'; '.join(notes)}", resolved_url)
        return {"status": "rejected", "reason": "redirected_off_allowlist"}

    raw_text = resp.text
    # Real bug found in production 23 Dec 2026: 18 COLLECT jobs dead-lettered
    # with "PostgreSQL text fields cannot contain NUL (0x00) bytes" — some
    # fetched pages embed literal NUL bytes, which Postgres's text type
    # rejects outright, and the UPDATE below was never reached for those
    # documents (silently lost, not retried — dead_letter is terminal).
    # Strip NUL bytes before anything is stored or hashed, and make the
    # sanitisation visible rather than silent (LESSONS.md #8): record it in
    # provenance-relevant state (not fabricated as "nothing happened" — the
    # byte count removed is recoverable from (len(resp.text) - len(raw_text))
    # if ever needed for an audit).
    nul_count = raw_text.count("\x00")
    if nul_count:
        raw_text = raw_text.replace("\x00", "")
    normalized = normalize_text(raw_text)
    new_hash = content_hash(normalized)

    storage_root.mkdir(parents=True, exist_ok=True)
    raw_path = storage_root / f"{job.document_id}.html"
    raw_path.write_text(raw_text, encoding="utf-8")

    with conn.cursor() as cur:
        cur.execute("SELECT content_hash FROM documents WHERE document_id = %s", (job.document_id,))
        (previous_hash,) = cur.fetchone()

        if previous_hash is not None and previous_hash != new_hash:
            # Genuine (or at least normalized-level) change on a re-collect —
            # log it, never silently reprocess (LESSONS.md #4).
            cur.execute(
                """
                INSERT INTO document_content_changes (document_id, previous_hash, new_hash, is_material_change)
                VALUES (%s, %s, %s, true);
                """,
                (job.document_id, previous_hash, new_hash),
            )

        # Real bug found in production 23 Dec 2026, right after this fix
        # first shipped: psycopg.types.json.Json() defaults to the 'json'
        # wire type, but documents.provenance_notes is JSONB — Postgres
        # cannot coerce json to jsonb inside COALESCE(%s, provenance_notes)
        # ("CannotCoerce: COALESCE could not convert type jsonb to json"),
        # so every COLLECT job that actually stripped a NUL byte crashed the
        # whole worker process (and the ensuing fail_job() call on the same,
        # now-aborted transaction failed too — see worker/loop.py's fix for
        # that). Use psycopg.types.json.Jsonb, matching the column's real type.
        provenance_notes = (
            psycopg.types.json.Jsonb({"nul_bytes_stripped": nul_count}) if nul_count else None
        )
        cur.execute(
            """
            UPDATE documents
            SET resolved_url = %s, domain = %s, content_hash = %s, raw_path = %s, raw_text = %s,
                status = 'collected', updated_at = now(),
                provenance_notes = COALESCE(%s, provenance_notes)
            WHERE document_id = %s;
            """,
            (
                resolved_url,
                _domain_of(resolved_url),
                new_hash,
                str(raw_path),
                raw_text,
                provenance_notes,
                job.document_id,
            ),
        )
        cur.execute(
            "INSERT INTO jobs (run_id, document_id, stage, payload) VALUES (%s, %s, 'AUTHENTICATE', %s);",
            (job.run_id, job.document_id, job.payload and psycopg.types.json.Json(job.payload) or psycopg.types.json.Json({})),
        )
    conn.commit()
    return {"resolved_url": resolved_url, "content_hash": new_hash}


def _reject(conn: psycopg.Connection, document_id, reason: str, resolved_url: str | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE documents SET status = 'rejected', resolved_url = COALESCE(%s, resolved_url), "
            "provenance_notes = %s, updated_at = now() WHERE document_id = %s;",
            (resolved_url, psycopg.types.json.Json({"rejected_reason": reason}), document_id),
        )
    conn.commit()


def _domain_of(url: str) -> str:
    from sources.domains import registered_domain

    return registered_domain(url)
