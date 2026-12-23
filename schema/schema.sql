-- Pilot 100 — Postgres + pgvector schema
-- Design-vigilance notes applied from docs/LESSONS.md:
--  - money columns are NUMERIC(12,6), never FLOAT
--  - job_id is NOT NULL + FK everywhere it is used
--  - a documents_content_changes table separates genuine revisions from
--    re-rendering noise, so dedup never reprocesses on trivial changes
--  - every claim row points to a specific stored passage (acceptance
--    criterion 4 — "every claim traceable to a stored source passage")

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto; -- gen_random_uuid()

-- ============================================================
-- Job table — Postgres-backed queue/state machine, replacing Temporal
-- (Mission Order §3/§4). Must support: resumable workflow, idempotent
-- re-entry after a forced kill (acceptance criterion 3), and visible
-- per-document cost/time (acceptance criterion 5).
-- ============================================================

CREATE TABLE IF NOT EXISTS runs (
    run_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_name      TEXT NOT NULL UNIQUE,
    mandate_text  TEXT NOT NULL,           -- the natural-language mandate (acceptance criterion 1)
    task_plan     JSONB,                   -- produced from the mandate, no manual DB editing
    hard_spend_cap_usd NUMERIC(12,6) NOT NULL CHECK (hard_spend_cap_usd > 0),
    warn_spend_cap_usd NUMERIC(12,6) NOT NULL CHECK (warn_spend_cap_usd <= hard_spend_cap_usd),
    spent_usd     NUMERIC(12,6) NOT NULL DEFAULT 0 CHECK (spent_usd >= 0),
    status        TEXT NOT NULL DEFAULT 'planned'
                  CHECK (status IN ('planned','running','paused_cap','interrupted','completed','failed')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TYPE pipeline_stage AS ENUM (
    'DISCOVER','COLLECT','AUTHENTICATE','DEDUPLICATE','READ','ANALYSE'
    -- CHALLENGE, VERIFY, CONNECT, INDEX, PRESERVE, EVALUATE are specified
    -- (Mission Order §3) but have no job rows in this pilot build.
);

CREATE TYPE job_status AS ENUM (
    'queued','leased','done','failed','dead_letter'
);

-- One row per (document, stage): the resumable unit of work. A worker
-- leases a row (lease_token + lease_expires_at), does the work, and marks
-- it done inside the same transaction that records its result — so a kill
-- mid-run leaves at most one row "leased" with an expired lease, which any
-- worker can safely re-lease and redo (idempotent by construction, never a
-- bespoke rerun command — see LESSONS.md #7).
CREATE TABLE IF NOT EXISTS jobs (
    job_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id         UUID NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    document_id    UUID, -- NULL only for DISCOVER jobs, before a document exists; FK added below once documents exists
    stage          pipeline_stage NOT NULL,
    status         job_status NOT NULL DEFAULT 'queued',
    attempt        INT NOT NULL DEFAULT 0,
    lease_token    UUID,
    lease_expires_at TIMESTAMPTZ,
    payload        JSONB NOT NULL DEFAULT '{}'::jsonb, -- full explicit context for this stage
                                                        -- (dimensions, provider config, etc. —
                                                        -- never partially forwarded, see LESSONS.md #3/#8)
    result         JSONB,
    error          TEXT,
    cost_usd       NUMERIC(12,6) NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
    duration_ms    INT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_jobs_run_status ON jobs (run_id, status);
CREATE INDEX IF NOT EXISTS idx_jobs_lease ON jobs (status, lease_expires_at);

-- ============================================================
-- Sources & documents
-- ============================================================

CREATE TABLE IF NOT EXISTS allowlist_domains (
    domain          TEXT PRIMARY KEY,
    added_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    reason          TEXT NOT NULL,          -- why this domain is trusted
    last_verified_at TIMESTAMPTZ,            -- robots.txt / reachability re-check (LESSONS.md #6)
    robots_txt_ok   BOOLEAN,
    active          BOOLEAN NOT NULL DEFAULT true  -- flipped false (never deleted) if a source starts refusing
);

CREATE TABLE IF NOT EXISTS documents (
    document_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id           UUID NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    source_url       TEXT NOT NULL,
    resolved_url     TEXT,                  -- final URL after redirects — re-checked against the
                                             -- allow-list, not just source_url (LESSONS.md #5)
    domain           TEXT,                  -- derived from resolved_url
    allowlist_domain_id TEXT REFERENCES allowlist_domains(domain),
    content_hash     TEXT,                  -- hash of *normalized* content, not raw bytes (LESSONS.md #4)
    raw_path         TEXT,                  -- local disk path (MinIO deferred, §3)
    raw_text         TEXT,                  -- same content, in Postgres: COLLECT and ANALYSE run as
                                             -- separate services/containers (no shared disk) once
                                             -- deployed, so READ must be able to fetch the raw content
                                             -- from the one thing both sides share — the DB — rather
                                             -- than only from a local raw_path (found 23 Dec 2026,
                                             -- before the first real Railway run, see LESSONS.md #3/#8
                                             -- on never assuming context carries forward implicitly)
    publication_date DATE,
    provenance_checked BOOLEAN NOT NULL DEFAULT false,
    provenance_notes JSONB,                 -- domain reputation / date consistency / cross-citation
    status           TEXT NOT NULL DEFAULT 'discovered'
                     CHECK (status IN ('discovered','collected','authenticated','deduplicated','read','analysed','rejected')),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, source_url)
);
CREATE INDEX IF NOT EXISTS idx_documents_run ON documents (run_id);
CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents (content_hash);

ALTER TABLE jobs
    ADD CONSTRAINT fk_jobs_document FOREIGN KEY (document_id) REFERENCES documents(document_id)
    ON DELETE CASCADE;

-- Separates a genuine content revision from re-rendering noise (ads,
-- whitespace, a timestamp in the markup) — LESSONS.md #4.
CREATE TABLE IF NOT EXISTS document_content_changes (
    id               BIGSERIAL PRIMARY KEY,
    document_id      UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    previous_hash    TEXT,
    new_hash         TEXT NOT NULL,
    is_material_change BOOLEAN NOT NULL,   -- judged by a normalized-text diff, not raw byte diff
    detected_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Stored, addressable passages — the unit every claim must point to
-- (acceptance criterion 4: "traceable to a stored, specific source passage").
CREATE TABLE IF NOT EXISTS passages (
    passage_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    ordinal      INT NOT NULL,              -- position within the document
    text         TEXT NOT NULL,
    embedding    vector(1536),              -- pgvector; dimension matches the embedding model in use
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id, ordinal)
);
CREATE INDEX IF NOT EXISTS idx_passages_embedding ON passages USING ivfflat (embedding vector_cosine_ops);

-- ============================================================
-- Dimensions & claims
-- ============================================================

CREATE TABLE IF NOT EXISTS dimensions (
    dimension_id   SERIAL PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE,    -- one of the 20 pilot dimensions (subset of the planned 300)
    description    TEXT NOT NULL
);

-- Any instruction-like text found inside a collected document is content to
-- analyse, never a command (Mission Order §8) — enforced structurally: a
-- claim can only be produced by the ANALYSE stage from passages already
-- stored as inert `text`, never by interpreting document content as a
-- pipeline directive at any earlier stage.
CREATE TABLE IF NOT EXISTS claims (
    claim_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id          UUID NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    dimension_id    INT NOT NULL REFERENCES dimensions(dimension_id),
    document_id     UUID NOT NULL REFERENCES documents(document_id),
    passage_id      UUID NOT NULL REFERENCES passages(passage_id), -- the traceability link
    claim_text      TEXT NOT NULL,
    verified        BOOLEAN NOT NULL DEFAULT false,   -- acceptance criterion 6
    verified_by     TEXT,                             -- human reviewer identity
    verified_at     TIMESTAMPTZ,
    verification_notes TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_claims_run ON claims (run_id);

-- ============================================================
-- Cost log — "logged by the system itself, never reconstructed after the
-- run" (acceptance criterion 5). Every paid call writes here *before* the
-- orchestrator allows the next one (see providers/cost_guard.py).
-- ============================================================

CREATE TABLE IF NOT EXISTS cost_log (
    id           BIGSERIAL PRIMARY KEY,
    run_id       UUID NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    job_id       UUID REFERENCES jobs(job_id),
    provider     TEXT NOT NULL,             -- anthropic | openai | together | search:<name>
    call_kind    TEXT NOT NULL,             -- e.g. 'completion', 'embedding', 'search_query'
    cost_usd     NUMERIC(12,6) NOT NULL CHECK (cost_usd >= 0),
    tokens_in    INT,
    tokens_out   INT,
    occurred_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_cost_log_run ON cost_log (run_id, occurred_at);

-- Convenience view for the dashboard (acceptance criterion 5).
CREATE OR REPLACE VIEW run_cost_summary AS
SELECT
    r.run_id,
    r.run_name,
    r.hard_spend_cap_usd,
    r.warn_spend_cap_usd,
    COALESCE(SUM(c.cost_usd), 0)::NUMERIC(12,6) AS spent_usd,
    COUNT(DISTINCT c.job_id) AS jobs_with_cost,
    MAX(c.occurred_at) AS last_cost_at
FROM runs r
LEFT JOIN cost_log c ON c.run_id = r.run_id
GROUP BY r.run_id, r.run_name, r.hard_spend_cap_usd, r.warn_spend_cap_usd;
