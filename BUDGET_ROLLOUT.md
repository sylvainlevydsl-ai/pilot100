# Durable reservations — 26 December 2026

Base: dc8e44a49c062ca68541468580e5170802e1f9f0 (master).
Status: implemented and tested locally; not deployed to Railway.

## Verified

18 tests pass on PostgreSQL 17.12, including simultaneous independent connections,
a subprocess killed with SIGKILL after reservation commit, settlement without double
counting, refusal of repeated paid jobs, upward rounding and refusal to claim jobs
for paused runs. No provider calls, production DB writes or paid expenditure.
The test database uses minimal schema fixtures, not the entire pgvector pipeline.

## Deployment procedure

1. Publish this branch and review the diff against the stated base.
2. Stop/drain every worker that can call providers. Retain database backup and deployed revision.
3. Reconcile existing in-flight paid calls with provider records. Do not assume they cost zero.
4. Apply schema/migrations/001_cost_reservations.sql to the production DB using its migration process.
5. Deploy all workers from the same revised commit. Mixed old/new workers are unsafe:
   old workers do not include reservations in their checks.
6. Validate schema and worker versions, then perform a bounded smoke test within the existing cap.
7. Reconcile costs/results before resuming any job that has a reservation. Do not delete
   reservations to force retry. Restore known output or establish the actual provider outcome.
8. Verify production logs and ledger before declaring this defect closed in production.

Rollback: stop all paid workers first. Keep reservation records and reconcile pending
calls; rolling code back alone is unsafe because old code ignores reservations.

## Remaining limits

This patch serializes reservations; it does not prove that estimates bound actual
provider charges. An actual charge above reservation is recorded and pauses the run,
but that charge already occurred. Provider retries and reliable upper bounds need
separate integration evidence. A crash after a paid call can leave output unavailable;
retries fail closed pending reconciliation. Exactly-once results are not demonstrated.
No change to the USD 300 cap or adopted principles.

The wider Pilot 100 acceptance criteria remain open: coverage of 90/100 documents,
end-to-end interruption/recovery, factual-claim samples, per-document dashboard,
human review, encrypted backup restoration and billing reconciliation.
