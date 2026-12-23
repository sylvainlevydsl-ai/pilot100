# HANDOVER — Pilot 100, Phase 1

*Written as the work is done, not after — per the Mission Order's "handover-ready documentation from day one" (§8). Last updated 23 Dec 2026.*

## What this is

A clean rebuild of the Polyphony Autonomous Research Engine pilot, started
23 Dec 2026 after the original codebase (commit `faf7ff0`, eight series of
fixes) could not be found in this account's GitHub (connected, zero repos)
or Google Drive (Mission Order document only). This is Phase 1 only:
**schema, project skeleton, security baseline** (Mission Order §5). Nothing
here processes a real document yet — that is Phase 2.

## What exists and has been verified to run

All of the below was exercised against a real local PostgreSQL 16 +
pgvector 0.6.0 instance on 23 Dec 2026, not just read for syntax:

| Piece | File(s) | Verified |
|---|---|---|
| Schema | `schema/schema.sql` | Applies cleanly (`psql -f`), no errors |
| Config / security baseline | `config/settings.py`, `config/.env.example` | Loads from env vars only; refuses to start with no positive hard cap |
| CLI — mandate → task plan | `cli/pilot100.py` (`init-run`) | Ran live: inserted a `runs` row + JSON task plan from a one-line natural-language mandate, no manual DB editing — **acceptance criterion 1** |
| CLI — live status | `cli/pilot100.py` (`status`) | Ran live against `run_cost_summary` view |
| Dashboard | `cli/dashboard.py` | Not yet run as a server in this session (Flask dev server) — code review only, not live-tested |
| Job table + worker loop | `worker/loop.py` | Ran live: claimed a job, **simulated a crash** (dropped the connection without completing it), confirmed the lease blocks immediate re-claim, then confirmed the job is safely re-claimable once the lease is treated as expired, with no duplicated row and `attempt` incrementing correctly — **acceptance criterion 3**, in miniature |
| Hard spend cap | `providers/cost_guard.py` | Ran live: recorded a real cost row, then confirmed a call that would cross the hard cap is **refused before being made** and the run is flipped to `paused_cap` — Mission Order §6; also covered by `tests/test_cost_guard.py` (2 passed) |
| Provenance check | `sources/provenance.py` | Code review only — not yet exercised against a real URL/redirect in this session |
| Provider-switch interface | `providers/` | Anthropic wired to the real SDK call shape (not invoked — no API key in this session); OpenAI/Together are explicit `NotImplementedError` stubs, Phase 2 work |

## What is deliberately NOT here yet (Phase 2+)

- Real DISCOVER/COLLECT/READ/ANALYSE logic — Phase 2 deliverable.
- A populated source allow-list — left empty on purpose; see
  `sources/allowlist.yaml` header for why.
- OpenAI and Together AI real calls.
- Any Supabase/managed-Postgres provisioning — Phase 1 was verified against
  a disposable local instance only.
- MinIO/S3, Temporal, full web UI, remaining 12-worker set, weekly
  auto-updates — all explicitly deferred by Mission Order §3.

## How to pick this up in a new session

```bash
cp config/.env.example config/.env   # fill in real values yourself — never in chat
scripts/init_db.sh                   # applies schema/schema.sql
python -m cli.pilot100 init-run "<your mandate text>"
python -m cli.pilot100 status <run_name>
python -m cli.dashboard              # http://localhost:8765
pytest tests/ -q
```

## Known open risk

**This code currently lives only in this cloud session's working
directory and the attached file delivered to Sylvain — it is not yet
pushed to a GitHub repository**, because GitHub, though now connected, has
zero repositories on this account. Creating an empty repo (on github.com,
or telling Claude an existing owner/repo to attach) is the next step to
stop this from being lost the way the original Pilot 100 codebase was.

## Design-vigilance notes carried over from the lost build

See `docs/LESSONS.md` — eight numbered points, each with the schema/code
decision it drove in this rebuild (e.g. `NUMERIC(12,6)` for all money
columns, `NOT NULL` + FK on `job_id`, re-checking the allow-list against the
*resolved* URL after redirects).
