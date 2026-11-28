-- Target production schema extras for Postgres + TimescaleDB + pgvector.
-- Tables themselves are created by SQLAlchemy (epistemic/db.py: init_db()).
-- Run after init_db() against the production database. NOT yet exercised in this build (no Docker available).
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

-- prices is the high-volume time series: hypertable on date
SELECT create_hypertable('prices', 'date', if_not_exists => TRUE, migrate_data => TRUE);

-- observations keyed by availability time for point-in-time ("as-of") queries
CREATE INDEX IF NOT EXISTS ix_obs_asof ON observations (dataset, entity_key, concept, period_end, available_at);

-- analogue / event embeddings (replaces the hashed bag-of-tokens stand-in)
CREATE TABLE IF NOT EXISTS state_embeddings (
  id BIGSERIAL PRIMARY KEY,
  dataset TEXT NOT NULL,
  entity_key TEXT NOT NULL,
  period_end DATE NOT NULL,
  available_at TIMESTAMPTZ NOT NULL,
  model TEXT NOT NULL,
  embedding vector(256) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_state_emb ON state_embeddings USING hnsw (embedding vector_cosine_ops);

-- ledger is append-only: forbid UPDATE/DELETE at the database level
CREATE OR REPLACE FUNCTION ledger_append_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'ledger_entries is append-only'; END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_ledger_append_only ON ledger_entries;
CREATE TRIGGER trg_ledger_append_only BEFORE UPDATE OR DELETE ON ledger_entries
  FOR EACH ROW EXECUTE FUNCTION ledger_append_only();
