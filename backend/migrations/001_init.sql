-- RAG Benchmark schema.
-- Every tenant table carries org_id and is protected by row-level security, so tenant
-- isolation does not depend on application code remembering a WHERE clause.
-- The API and workers connect as rag_app (no BYPASSRLS, not the table owner) and set
-- app.org_id for each transaction.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rag_app') THEN
    CREATE ROLE rag_app LOGIN PASSWORD 'rag_app' NOBYPASSRLS;
  END IF;
END $$;

CREATE OR REPLACE FUNCTION current_org() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('app.org_id', true), '')::uuid
$$;

CREATE TABLE orgs (
  org_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name        text NOT NULL,
  settings    jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE members (
  org_id      uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  user_id     text NOT NULL,
  email       text,
  role        text NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'admin', 'member')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, user_id)
);

-- Bring-your-own model keys, encrypted by the API before they are stored.
CREATE TABLE org_secrets (
  org_id      uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  name        text NOT NULL,
  ciphertext  text NOT NULL,
  hint        text,
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, name)
);

CREATE TABLE projects (
  project_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  name        text NOT NULL,
  description text NOT NULL DEFAULT '',
  gate_config jsonb NOT NULL DEFAULT '{"floors": {"hit_rate": 0.6, "mrr": 0.4}, "max_drop": 0.05, "ci_subset": 20}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE document_sets (
  document_set_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  project_id      uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
  name            text NOT NULL,
  source_type     text NOT NULL DEFAULT 'upload' CHECK (source_type IN ('upload', 'github', 'drive', 'local')),
  source_uri      text,
  status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'indexing', 'ready', 'failed')),
  error           text,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE documents (
  document_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  document_set_id uuid NOT NULL REFERENCES document_sets ON DELETE CASCADE,
  filename        text NOT NULL,
  title           text,
  storage_path    text NOT NULL,
  content_hash    text NOT NULL,
  source_url      text,
  mime_type       text,
  text            text,
  n_chars         int NOT NULL DEFAULT 0,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (document_set_id, filename)
);
CREATE INDEX documents_set_idx ON documents (document_set_id);

CREATE TABLE chunk_configs (
  chunk_config_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  project_id      uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
  chunk_size      int NOT NULL CHECK (chunk_size BETWEEN 64 AND 8192),
  overlap         int NOT NULL CHECK (overlap >= 0),
  UNIQUE (project_id, chunk_size, overlap)
);

-- One row per (document set, chunk config, embedding model): the unit that gets indexed.
CREATE TABLE indexes (
  document_set_id uuid NOT NULL REFERENCES document_sets ON DELETE CASCADE,
  chunk_config_id uuid NOT NULL REFERENCES chunk_configs ON DELETE CASCADE,
  embedding_model text NOT NULL,
  org_id          uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'indexing', 'ready', 'failed')),
  n_chunks        int NOT NULL DEFAULT 0,
  n_tokens        bigint NOT NULL DEFAULT 0,
  error           text,
  updated_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (document_set_id, chunk_config_id, embedding_model)
);

CREATE TABLE chunks (
  chunk_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  document_id     uuid NOT NULL REFERENCES documents ON DELETE CASCADE,
  document_set_id uuid NOT NULL REFERENCES document_sets ON DELETE CASCADE,
  chunk_config_id uuid NOT NULL REFERENCES chunk_configs ON DELETE CASCADE,
  embedding_model text NOT NULL,
  ord             int NOT NULL,
  text            text NOT NULL,
  n_tokens        int NOT NULL,
  -- Dimension depends on the embedding model (1536 for text-embedding-3-small,
  -- 384 for the local bge-small model). Each model gets its own partial HNSW index.
  embedding       vector,
  tsv             tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX chunks_lookup_idx ON chunks (document_set_id, chunk_config_id, embedding_model);
CREATE INDEX chunks_document_idx ON chunks (document_id);
CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
CREATE INDEX chunks_hnsw_1536 ON chunks USING hnsw ((embedding::vector(1536)) vector_cosine_ops)
  WHERE embedding_model = 'openai:text-embedding-3-small';
CREATE INDEX chunks_hnsw_384 ON chunks USING hnsw ((embedding::vector(384)) vector_cosine_ops)
  WHERE embedding_model = 'local:BAAI/bge-small-en-v1.5';

CREATE TABLE test_sets (
  test_set_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  project_id      uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
  document_set_id uuid NOT NULL REFERENCES document_sets ON DELETE CASCADE,
  name            text NOT NULL,
  version         int NOT NULL DEFAULT 1,
  status          text NOT NULL DEFAULT 'draft' CHECK (status IN ('drafting', 'draft', 'frozen', 'failed')),
  parent_id       uuid REFERENCES test_sets ON DELETE SET NULL,
  drafted_by      text,
  error           text,
  frozen_at       timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE test_cases (
  test_case_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id             uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  test_set_id        uuid NOT NULL REFERENCES test_sets ON DELETE CASCADE,
  position           int NOT NULL DEFAULT 0,
  question           text NOT NULL,
  reference_answer   text NOT NULL,
  -- A short quote from the source document that supports the reference answer.
  -- Used for retrieval metrics that need no LLM (hit rate, MRR).
  evidence           text,
  source_document_id uuid REFERENCES documents ON DELETE SET NULL,
  review_status      text NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending', 'approved', 'deleted')),
  origin             text NOT NULL DEFAULT 'llm' CHECK (origin IN ('llm', 'manual', 'import')),
  edited             boolean NOT NULL DEFAULT false,
  in_ci_subset       boolean NOT NULL DEFAULT false,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX test_cases_set_idx ON test_cases (test_set_id, position);

CREATE TABLE setups (
  setup_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  project_id  uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
  name        text NOT NULL,
  -- chunk_size, overlap, search_mode, top_k, reranker, rerank_candidates,
  -- embedding_model, answer_model
  config      jsonb NOT NULL,
  archived    boolean NOT NULL DEFAULT false,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE runs (
  run_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  project_id   uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
  test_set_id  uuid NOT NULL REFERENCES test_sets,
  setup_ids    uuid[] NOT NULL,
  status       text NOT NULL DEFAULT 'queued'
               CHECK (status IN ('queued', 'running', 'completed', 'failed', 'budget_exceeded')),
  trigger      text NOT NULL DEFAULT 'ui' CHECK (trigger IN ('ui', 'ci', 'cli')),
  git_sha      text,
  git_ref      text,
  subset       int,
  token_budget bigint NOT NULL,
  tokens_used  bigint NOT NULL DEFAULT 0,
  cost_usd     numeric(12, 6) NOT NULL DEFAULT 0,
  -- Exact snapshot of what ran: test set version, setup configs, judge model.
  snapshot     jsonb NOT NULL DEFAULT '{}'::jsonb,
  jobs_total   int NOT NULL DEFAULT 0,
  jobs_done    int NOT NULL DEFAULT 0,
  summary      jsonb,
  error        text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  started_at   timestamptz,
  finished_at  timestamptz
);
CREATE INDEX runs_project_idx ON runs (project_id, created_at DESC);

CREATE TABLE run_results (
  result_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  run_id       uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
  setup_id     uuid NOT NULL REFERENCES setups,
  test_case_id uuid NOT NULL REFERENCES test_cases,
  answer       text,
  contexts     jsonb NOT NULL DEFAULT '[]'::jsonb,
  scores       jsonb NOT NULL DEFAULT '{}'::jsonb,
  latency_ms   int,
  retrieval_ms int,
  tokens_in    int NOT NULL DEFAULT 0,
  tokens_out   int NOT NULL DEFAULT 0,
  judge_tokens int NOT NULL DEFAULT 0,
  -- cost_usd is what the setup itself costs per question (query embedding + answer);
  -- judge_cost_usd is the evaluation overhead, reported separately.
  cost_usd       numeric(12, 6) NOT NULL DEFAULT 0,
  judge_cost_usd numeric(12, 6) NOT NULL DEFAULT 0,
  error        text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, setup_id, test_case_id)
);
CREATE INDEX run_results_run_idx ON run_results (run_id, setup_id);

CREATE TABLE baselines (
  project_id  uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
  setup_id    uuid NOT NULL REFERENCES setups ON DELETE CASCADE,
  org_id      uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  run_id      uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
  set_by      text,
  set_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, setup_id)
);

CREATE TABLE api_tokens (
  token_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  project_id   uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
  name         text NOT NULL,
  token_hash   text NOT NULL UNIQUE,
  prefix       text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz,
  revoked_at   timestamptz
);

CREATE TABLE usage_events (
  event_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  project_id  uuid REFERENCES projects ON DELETE CASCADE,
  run_id      uuid REFERENCES runs ON DELETE CASCADE,
  kind        text NOT NULL CHECK (kind IN ('embed', 'answer', 'judge', 'draft')),
  model       text NOT NULL,
  tokens      bigint NOT NULL,
  cost_usd    numeric(12, 6) NOT NULL DEFAULT 0,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX usage_events_org_idx ON usage_events (org_id, created_at);

-- Background jobs, so a 202 response can hand back an id the client can poll.
CREATE TABLE jobs (
  job_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL REFERENCES orgs ON DELETE CASCADE,
  kind        text NOT NULL,
  ref_id      uuid,
  status      text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
  error       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);

-- Row-level security on every tenant table.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'orgs', 'members', 'org_secrets', 'projects', 'document_sets', 'documents', 'chunk_configs',
    'indexes', 'chunks', 'test_sets', 'test_cases', 'setups', 'runs', 'run_results',
    'baselines', 'api_tokens', 'usage_events', 'jobs'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY org_isolation ON %I USING (org_id = current_org()) WITH CHECK (org_id = current_org())', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO rag_app', t);
  END LOOP;
END $$;

GRANT EXECUTE ON FUNCTION current_org() TO rag_app;
GRANT USAGE ON SCHEMA public TO rag_app;
