# Pilot 100 — Polyphony Autonomous Research Engine

Scoped pilot of the Polyphony Autonomous Research Engine: discovers, collects,
authenticates and analyses documentary sources on a named subject, judged
against the acceptance criteria in the Mission Order (`docs/MISSION_ORDER.md`).

This is a **rebuild**, not a recovery: the original Pilot 100 codebase (eight
series of fixes, commit `faf7ff0`) could not be located in this account's
GitHub or Google Drive after an explicit search on 23 Dec 2026. This codebase
starts clean from the Mission Order's acceptance criteria (§7) and
constraints (§8). Known bug patterns from the prior build are kept as
design-vigilance notes in `docs/LESSONS.md`, not as code — nothing here is a
verbatim restoration.

## Scope (Mission Order §3)

In scope: Postgres-backed job table (not Temporal) · DISCOVER → COLLECT →
AUTHENTICATE → DEDUPLICATE → READ → ANALYSE · 2–3 consolidated services, not
twelve · 100 sources × 20 dimensions.

Deferred (not built now): Temporal, S3/MinIO, full web UI, full 12-worker
set, weekly auto-updates.

## Mandated technology (§4)

Python · PostgreSQL · pgvector · local disk · Postgres job table ·
Anthropic / OpenAI / Together AI behind one provider-switch interface ·
one costed search API + documented source allow-list · CLI + dashboard.

## Status

Phase 1 (schema, skeleton, security baseline) — in progress, 23 Dec 2026.
See `docs/HANDOVER.md` for the current state of every piece.

## Quick start

```bash
cp config/.env.example config/.env   # fill in your own values, never commit it
scripts/init_db.sh                   # creates schema in a local/managed Postgres
python -m cli.pilot100 --help
```

No API key, password or credential is ever typed in chat with Claude; set
them in `config/.env` yourself (§8 — environment variables / secrets
manager only, least privilege, per-provider, rotated).
