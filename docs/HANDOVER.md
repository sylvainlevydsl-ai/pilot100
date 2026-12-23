# HANDOVER — Pilot 100

*Written as the work is done, not after — per the Mission Order's "handover-ready documentation from day one" (§8). Last updated 23 Dec 2026, after Phase 2.*

## What this is

A clean rebuild of the Polyphony Autonomous Research Engine pilot, started
23 Dec 2026 after the original codebase (commit `faf7ff0`, eight series of
fixes) could not be found in this account's GitHub or Google Drive. Phase 1
(schema, skeleton, security baseline) and Phase 2 (DISCOVER/COLLECT/
AUTHENTICATE/DEDUPLICATE/READ/ANALYSE implemented and exercised end to end)
are both done. **Pilot 100 itself — a real run on 100 real documents for a
real research mandate — has NOT started.** See "What is still needed before
that" below.

## Status key (used throughout this document)

So that no status report can be mistaken for more than it is:

- **IMPLEMENTED** — the code exists and does what its docstring says.
- **TESTED WITH SIMULATION** — executed for real against a real local
  Postgres+pgvector instance, but every external network call (Tavily,
  OpenAI, Anthropic, page fetches, robots.txt) was intercepted at the HTTP
  transport boundary and fed a canned response. Proves the pipeline's own
  logic — control flow, state transitions, cost accounting, traceability —
  works; proves nothing about the real APIs' actual behaviour, latency, or
  cost.
- **TESTED AGAINST REAL SERVICES** — a real paid or free-tier call actually
  reached Tavily/OpenAI/Anthropic/a real web page. **Not yet done** — this
  environment's outbound network is restricted to package registries and
  GitHub; it cannot reach these hosts at all, with or without real API
  keys. This has to happen on a machine (yours, or a provisioned host) that
  can reach the open internet.
- **PILOT 100 EXECUTED** — the actual mandate has run against 100 real
  documents and been judged against Mission Order §7. Not started; depends
  on all of the above plus a real subject, a provisioned database, and real
  API keys (none of which exist yet).

## Component-by-component status

| Component | File(s) | Status |
|---|---|---|
| Schema | `schema/schema.sql` | TESTED WITH SIMULATION (applies cleanly; exercised by every stage below) |
| Config / security baseline | `config/settings.py` | IMPLEMENTED, exercised throughout |
| CLI: mandate → task plan | `cli/pilot100.py` (`init-run`) | TESTED WITH SIMULATION — acceptance criterion 1 |
| CLI: submit / claims / status | `cli/pilot100.py` | IMPLEMENTED; `submit`/`claims` not yet exercised by the validation script (it drives the pipeline directly) — worth a quick manual check before a real run |
| Dashboard | `cli/dashboard.py` | IMPLEMENTED, not run as a live server this session |
| Job table + worker loop | `worker/loop.py` | TESTED WITH SIMULATION — survives a simulated crash (Phase 1) and chains all 6 stages (Phase 2) |
| Hard spend cap | `providers/cost_guard.py` | TESTED WITH SIMULATION — refuses a DISCOVER call that would exceed the cap and pauses the run, confirmed live in both Phase 1 (unit test) and Phase 2 (full pipeline) |
| DISCOVER (Tavily) | `pipeline/discover.py`, `providers/search.py` | TESTED WITH SIMULATION — query → documents → COLLECT jobs |
| COLLECT (fetch, robots.txt, redirect-safe allow-list) | `pipeline/collect.py`, `sources/robots.py` | TESTED WITH SIMULATION — robots-disallow rejection, redirect-to-allowed-domain survival, and redirect-off-allowlist rejection all exercised and passing |
| AUTHENTICATE (provenance) | `pipeline/authenticate.py`, `sources/provenance.py` | TESTED WITH SIMULATION — domain check wired in; date-consistency and cross-citation checks are IMPLEMENTED but minimal (cross-citation always reports "not checked", never fabricated as true) |
| DEDUPLICATE | `pipeline/deduplicate.py` | IMPLEMENTED; not yet exercised by an actual duplicate-content case in the validation script (worth adding before a real run) |
| READ (passages + embeddings) | `pipeline/read.py`, `providers/embeddings.py` | TESTED WITH SIMULATION — real OpenAI embeddings call shape, simulated response |
| ANALYSE (claims, traceability) | `pipeline/analyse.py`, `providers/anthropic_provider.py` | TESTED WITH SIMULATION — one call per (passage, dimension), claim mechanically linked to its passage_id, confirmed by an explicit traceability check in the validation script |
| Provider-switch interface | `providers/` | Anthropic: real SDK call shape, simulated transport. OpenAI (chat)/Together: still explicit `NotImplementedError` stubs — not needed for Phase 2's ANALYSE path, which uses Anthropic |
| Source allow-list | `sources/allowlist.yaml` | Still empty, by design — see its own header |

## Real bugs found by actually running this (not by review)

Phase 2 local validation (23 Dec 2026) found and fixed two genuine bugs:

1. **`tldextract`'s default instance does a live network fetch** to
   publicsuffix.org to refresh its suffix list, which this sandboxed
   environment's network allowlist blocks outright — and which would make
   domain-matching (the thing that decides whether a document stays inside
   the allow-list, Mission Order §8) silently depend on a third-party host
   being reachable, and potentially non-deterministic across environments
   or over time. Fixed: `sources/domains.py` pins a no-fetch instance.
   Regression test: `tests/test_domains.py`.
2. A test-fixture bug (not a pipeline bug) surfaced the same issue from
   the other side: `.example` hostnames used as test fixtures don't
   actually have a registrable suffix in the real public suffix list (it's
   RFC 2606 reserved-for-documentation, never delegated) — switched the
   fixtures to real-suffix hostnames (`.com`, `.net`).

## What is still needed before Pilot 100 can actually run

- A **real research subject/mandate** from Sylvain — nothing here invents
  one.
- A **populated source allow-list** (`sources/allowlist.yaml`), reviewed
  domain by domain for the real subject — left empty on purpose (see its
  header).
- **Database hosting provisioned** (Supabase was the choice in the lost
  build — not yet re-decided or provisioned here).
- **Real API keys** (Anthropic, OpenAI, Tavily) set via `config/.env`,
  never in chat.
- A machine that can actually reach Tavily/OpenAI/Anthropic over the
  network to move from TESTED WITH SIMULATION to TESTED AGAINST REAL
  SERVICES — confirmed 23 Dec 2026 that neither this cloud session nor
  the device bridge to Sylvain's own Mac can (both follow the same
  account-level network allowlist, which blocks Tavily and OpenAI).
  `docs/DEPLOY_RAILWAY.md` covers deploying outside any Claude session
  (Railway, which Sylvain already has an account with) as the way past
  this — not yet done, since it needs Sylvain's own account actions.
- `DEDUPLICATE`'s actual duplicate-content path and `cli submit`/`claims`
  exercised directly (noted above).
- A small real test run (3-5 documents, explicit spend cap, success/failure
  criteria) BEFORE the full 100-document Pilot 100 run — this was the
  agreed practice in the lost build and is worth keeping.

## How to pick this up in a new session

```bash
cp config/.env.example config/.env   # fill in real values yourself — never in chat
scripts/init_db.sh                   # applies schema/schema.sql
python -m cli.pilot100 seed-dimensions "dimension-one" "dimension-two" ...
python -m cli.pilot100 init-run "<your mandate text>"
python -m cli.pilot100 submit <run_name> --query "..." --dimension "dimension-one"
python -m worker.runner collect    # terminal 1: DISCOVER/COLLECT/AUTHENTICATE/DEDUPLICATE
python -m worker.runner analyse    # terminal 2: READ/ANALYSE
python -m cli.pilot100 status <run_name>
python -m cli.pilot100 claims <run_name>
python -m cli.dashboard            # http://localhost:8765
pytest tests/ -q
python scripts/validate_phase2_local.py   # full simulated end-to-end check
```

## Design-vigilance notes carried over from the lost build

See `docs/LESSONS.md` — eight numbered points, each with the schema/code
decision it drove in this rebuild.

## Repository

Pushed to `github.com/sylvainlevydsl-ai/pilot100` (23 Dec 2026) — required
installing the Claude GitHub App separately from the claude.ai connector
(the connector alone gave read access; push needed the App's own
installation, configured on `pilot100` explicitly).
