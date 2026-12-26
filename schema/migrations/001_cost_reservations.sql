-- Additive migration. Stop all old workers before applying and deploying.
-- No existing rows are altered or deleted. Outstanding calls require reconciliation.
CREATE TABLE IF NOT EXISTS cost_reservations (
    reservation_id UUID PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES runs(run_id),
    job_id UUID REFERENCES jobs(job_id),
    reserved_usd NUMERIC(12,6) NOT NULL CHECK (reserved_usd > 0),
    actual_usd NUMERIC(12,6) CHECK (actual_usd >= 0),
    state TEXT NOT NULL DEFAULT 'reserved' CHECK (state IN ('reserved','settled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    settled_at TIMESTAMPTZ,
    CHECK ((state = 'reserved' AND actual_usd IS NULL AND settled_at IS NULL)
        OR (state = 'settled' AND actual_usd IS NOT NULL AND settled_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS cost_reservations_job ON cost_reservations(run_id,job_id) WHERE job_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS cost_reservations_outstanding ON cost_reservations(run_id) WHERE state = 'reserved';
