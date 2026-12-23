# HANDOVER — Pilot 100

*Written as the work is done, not after — per the Mission Order's "handover-ready documentation from day one" (§8). Last updated 23 Dec 2026, ~16h50 UTC, after the real production run on Railway. Supersedes the "Pilot 100 has NOT started" statement below, which was true when first written (right after Phase 2's local simulation, same morning) and is now stale — left visible, struck through, rather than silently deleted, so the inconsistency ChatGPT flagged is traceable rather than erased.*

## What this is

A clean rebuild of the Polyphony Autonomous Research Engine pilot, started
23 Dec 2026 after the original codebase (commit `faf7ff0`, eight series of
fixes) could not be found in this account's GitHub or Google Drive. Phase 1
(schema, skeleton, security baseline) and Phase 2 (DISCOVER/COLLECT/
AUTHENTICATE/DEDUPLICATE/READ/ANALYSE implemented and exercised end to end)
are both done.

~~**Pilot 100 itself — a real run on 100 real documents for a real research
mandate — has NOT started.**~~ **This was true at the time it was written
(23 Dec 2026, late morning, right after Phase 2's local simulation). It is
no longer true: the same day, a real run (`pilot100-run1`) was deployed to
Railway with real API keys and has been executing against real documents
since the afternoon.** See "Pilot 100 run status" below for the current,
up-to-date state — that section is the one to trust, not this one.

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
  reached Tavily/OpenAI/Anthropic/a real web page. **Done, 23 Dec 2026**,
  via Railway (not from any Claude session — this environment's outbound
  network is still restricted to package registries and GitHub and still
  cannot reach these hosts, with or without real API keys; Railway, where
  Sylvain already had an account, is the host that can).
- **PILOT 100 EXECUTED** — the actual mandate has run against real
  documents and is being judged against Mission Order §7. **In progress
  since 23 Dec 2026, afternoon** — see "Pilot 100 run status" below for
  exactly how far, with real numbers, not an aspirational label.

## Pilot 100 run status (23 Dec 2026, ~16h50 UTC — read this section first)

Real subject: the China–US rivalry (chosen by Sylvain from 3 options), 20
dimensions seeded, 11-domain allow-list populated and robots.txt-checked
domain by domain. Run name `pilot100-run1`, deployed as three Railway
services (`pilot100-collect`, `pilot100-analyse`, `pilot100-dashboard`)
sharing one Postgres+pgvector instance, real Anthropic/OpenAI/Tavily keys
(entered by Sylvain himself in Railway's own UI, never in any chat).

As of this check: 208 documents collected (194 accepted past COLLECT, 14
rejected by the allow-list/robots.txt check), 11,043 of ~18,000+ ANALYSE
jobs (one per passage × dimension pair) completed, 380 claims produced,
$18.47 spent against a **$20 hard cap** (warn cap $15, already crossed).
**The run has not finished and will not finish at this cap** — `CostGuard`
will refuse the next call that would exceed $20 and flip the run to
`paused_cap` (this is the cap working as designed, Mission Order §6 — not
a malfunction), leaving several thousand ANALYSE jobs permanently queued
unless the cap is raised. The full six-criteria evaluation, with evidence
for each, is written up separately for Sylvain and ChatGPT (not duplicated
here to avoid two documents drifting out of sync) — ask for the "Pilot 100
— Bilan et réponse à la demande de clôture" document if this file is being
read without it.

Three real production bugs were found and fixed during this run (in
addition to the two found during Phase 2 local simulation, below):
empty/cross-pasted API key values in Railway's env vars (operational, not
code — Sylvain's own fix each time), the installed Anthropic SDK dropping
the `temperature` kwarg, the Anthropic API rejecting `reasoning_effort`
(replaced server-side by a token-budget `thinking` config), a response
occasionally containing a `ThinkingBlock` before the `TextBlock` (fixed by
scanning for the text-bearing block instead of assuming `content[0]`), and
18 COLLECT jobs lost to literal NUL bytes in fetched pages that Postgres's
`text` type rejects (fixed by stripping them before storage, with the
strip count recorded in `provenance_notes`, never silent). See
`pilot100-lessons-23-dec-2026` (Claude's own memory, not in this repo) for
the full dated account of each.

**Known gap, not yet fixed**: reviewing the crash-recovery design against
Mission Order criterion 3 ("no duplicated work") found a real, if so-far
unexercised, race window — `handle_analyse` commits the claim insert and
the cost-log write *inside* its own transaction, separately from
`complete_job`'s final status update. A crash between those two commits
would leave the job `leased`, get it re-claimed after lease expiry, and
re-run the paid call and the claim insert a second time for the same
passage × dimension. **No duplicate claims exist in production as of this
writing** (checked directly: `SELECT passage_id, dimension_id, count(*)
FROM claims GROUP BY 1,2 HAVING count(*) > 1` returns zero rows) — the
crashes/retries that did happen this run all failed *before* reaching the
claim insert, so this gap hasn't actually fired yet. It should be closed
(wrap the claim insert and `complete_job`'s update in one transaction, or
add a unique constraint on `(passage_id, dimension_id)` as a backstop)
before this is relied on for anything beyond a pilot. Listed here rather
than silently fixed, per Sylvain's "preserve everything already done,
nothing new without demonstrated necessity" instruction for this review.

## Component-by-component status

| Component | File(s) | Status |
|---|---|---|
| Schema | `schema/schema.sql` | TESTED AGAINST REAL SERVICES — applied to production Postgres, carries real data for 208 documents |
| Config / security baseline | `config/settings.py` | IMPLEMENTED, exercised throughout |
| CLI: mandate → task plan | `cli/pilot100.py` (`init-run`) | TESTED AGAINST REAL SERVICES — acceptance criterion 1, real run `pilot100-run1` created this way |
| CLI: submit / claims / status | `cli/pilot100.py` | TESTED AGAINST REAL SERVICES — `submit` used for all real DISCOVER batches this run (one bug found and fixed: a `conn.commit()` issued after the `with` block had already closed the connection — cosmetic, insert had already succeeded via the implicit commit, but masked a risk of redundant resubmission) |
| Dashboard | `cli/dashboard.py` | TESTED AGAINST REAL SERVICES — live at a generated Railway domain, confirmed reading real production data |
| Job table + worker loop | `worker/loop.py` | TESTED AGAINST REAL SERVICES — chained all 6 stages on real documents; survived repeated real failures (bad keys, SDK errors, a malformed response) via its dead-letter/requeue path — see the known gap above for the one scenario not yet exercised |
| Hard spend cap | `providers/cost_guard.py` | TESTED AGAINST REAL SERVICES — real spend tracked to the cent in production ($18.47 of $20 as of this writing); not yet observed actually refusing a call and setting `paused_cap` in production (expected imminently at current spend) |
| DISCOVER (Tavily) | `pipeline/discover.py`, `providers/search.py` | TESTED AGAINST REAL SERVICES — real Tavily queries, scoped to the allow-list via `include_domains` after an early batch returned zero allow-listed results without it |
| COLLECT (fetch, robots.txt, redirect-safe allow-list) | `pipeline/collect.py`, `sources/robots.py` | TESTED AGAINST REAL SERVICES — 190 real documents collected, 18 lost to a real NUL-byte bug (fixed) |
| AUTHENTICATE (provenance) | `pipeline/authenticate.py`, `sources/provenance.py` | TESTED AGAINST REAL SERVICES — 179 real documents authenticated; date-consistency and cross-citation checks remain minimal (cross-citation always reports "not checked", never fabricated as true) — unchanged from Phase 2, still an honest gap |
| DEDUPLICATE | `pipeline/deduplicate.py` | TESTED AGAINST REAL SERVICES (plus a deliberate synthetic-duplicate test against production, cleaned up afterward) — 179 real documents deduplicated, 0 naturally-occurring duplicates in this corpus so far |
| READ (passages + embeddings) | `pipeline/read.py`, `providers/embeddings.py` | TESTED AGAINST REAL SERVICES — real OpenAI embeddings calls, 176 documents read into passages |
| ANALYSE (claims, traceability) | `pipeline/analyse.py`, `providers/anthropic_provider.py` | TESTED AGAINST REAL SERVICES — 11,043+ real Anthropic calls, 380 real claims, each mechanically linked to a passage_id; a hand-checked sample of 3 confirmed grounded in the passage text (acceptance criterion 4) |
| Provider-switch interface | `providers/` | Anthropic: real SDK, real production traffic, 3 real compatibility bugs found and fixed this run (see above). OpenAI (chat)/Together: still explicit `NotImplementedError` stubs — not needed for Phase 2's ANALYSE path, which uses Anthropic |
| Source allow-list | `sources/allowlist.yaml` | Populated for the real subject: 11 domains, each robots.txt-checked individually before being added |

## Real bugs found by actually running this (not by review)

Phase 2 local validation (23 Dec 2026, morning) found and fixed two genuine bugs:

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

Production (23 Dec 2026, afternoon) found and fixed five more real bugs —
see "Pilot 100 run status" above for the first four (API key, SDK
`temperature`, `reasoning_effort` rejection, `ThinkingBlock`/NUL bytes) in
one place with their production evidence; the `cli submit()` connection-
commit bug is listed in the CLI row above.

## What is still needed

Updated from the original pre-run list — most of it is now done:

- ~~A real research subject/mandate~~ — done: China–US rivalry, 20 dimensions.
- ~~A populated source allow-list~~ — done: 11 domains.
- ~~Database hosting provisioned~~ — done: Railway + pgvector image.
- ~~Real API keys~~ — done: entered by Sylvain in Railway's UI.
- ~~A machine that can reach Tavily/OpenAI/Anthropic~~ — done: Railway.
- ~~`DEDUPLICATE`'s actual duplicate-content path and `cli submit`/`claims`
  exercised directly~~ — done, both in production.
- **Decide the spend cap**: the deployed hard cap ($20) is well under the
  Mission Order's own §6 budget authorization ($50-300 for 100 documents ×
  20 dimensions) and under this pilot's actual scope (208 documents). Raise
  it (Sylvain, in Railway's UI) if the full 20-dimension analysis is meant
  to complete, or accept the pilot as judged on a partial but already
  acceptance-criteria-relevant sample — this is Sylvain's call, not a
  technical one.
- **Close the duplicate-claim race window** described above, before
  relying on this beyond a pilot (recommended, not yet done).
- A small real test run (3-5 documents) before a full run was the agreed
  practice in the lost build; this run went straight to the full 20
  dimensions instead (Sylvain's choice, made after the first 9-document
  real test passed). Worth noting for any future run, not a defect in this
  one.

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

For the real production deployment actually used for `pilot100-run1`, see
`docs/DEPLOY_RAILWAY.md` instead — the above is for local/simulated work.

## Design-vigilance notes carried over from the lost build

See `docs/LESSONS.md` — eight numbered points, each with the schema/code
decision it drove in this rebuild.

## Repository

Pushed to `github.com/sylvainlevydsl-ai/pilot100` (23 Dec 2026) — required
installing the Claude GitHub App separately from the claude.ai connector
(the connector alone gave read access; push needed the App's own
installation, configured on `pilot100` explicitly).
