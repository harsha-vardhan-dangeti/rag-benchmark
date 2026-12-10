# Data model

The schema is created by [`backend/migrations/001_init.sql`](../backend/migrations/001_init.sql) and adjusted by
the numbered files after it. It is
Postgres 17 with the `vector` (pgvector) and `pgcrypto` extensions. Every table except `schema_migrations` has an
`org_id` column and a forced row-level security policy (see [Auth and security](auth-and-security.md#tenant-isolation)).

- [Entity relationships](#entity-relationships)
- [Tables](#tables)
- [Lifecycles](#lifecycles)
- [Indexes and search](#indexes-and-search)
- [JSON columns](#json-columns)
- [Changing the schema](#changing-the-schema)

## Entity relationships

`org_id` and the timestamp columns are left out of the diagram to keep it readable. Every table has `org_id`
pointing at `orgs`.

```mermaid
erDiagram
    orgs ||--o{ members : has
    orgs ||--o{ org_secrets : stores
    orgs ||--o{ projects : owns
    orgs ||--o{ usage_events : meters
    orgs ||--o{ jobs : tracks

    projects ||--o{ document_sets : has
    projects ||--o{ chunk_configs : uses
    projects ||--o{ test_sets : has
    projects ||--o{ setups : has
    projects ||--o{ runs : has
    projects ||--o{ baselines : has
    projects ||--o{ api_tokens : "scopes"

    document_sets ||--o{ documents : contains
    document_sets ||--o{ indexes : "indexed as"
    chunk_configs ||--o{ indexes : "chunked by"
    documents ||--o{ chunks : "split into"
    indexes ||--o{ chunks : "groups (set, config, model)"

    document_sets ||--o{ test_sets : "exam about"
    test_sets ||--o{ test_cases : contains
    test_sets |o--o{ test_sets : "parent of new version"
    documents |o--o{ test_cases : "source of"

    test_sets ||--o{ runs : "answered in"
    runs ||--o{ run_results : produces
    setups ||--o{ run_results : "answered by"
    test_cases ||--o{ run_results : "answer to"
    setups ||--o| baselines : "compared against"
    runs ||--o{ baselines : "chosen as"

    orgs {
        uuid org_id PK
        text name
        jsonb settings
    }
    members {
        uuid org_id PK
        text user_id PK
        text email
        text role "owner, admin, member"
    }
    org_secrets {
        uuid org_id PK
        text name PK
        text ciphertext "Fernet"
        text hint
    }
    projects {
        uuid project_id PK
        text name
        text description
        jsonb gate_config
    }
    document_sets {
        uuid document_set_id PK
        uuid project_id FK
        text source_type "upload, github, local"
        text source_uri
        text status
    }
    documents {
        uuid document_id PK
        uuid document_set_id FK
        text filename "unique per set"
        text storage_path
        text content_hash "sha256"
        text text "NULL until parsed"
    }
    chunk_configs {
        uuid chunk_config_id PK
        uuid project_id FK
        int chunk_size
        int overlap
    }
    indexes {
        uuid document_set_id PK
        uuid chunk_config_id PK
        text embedding_model PK
        text status
        int n_chunks
    }
    chunks {
        uuid chunk_id PK
        uuid document_id FK
        uuid document_set_id FK
        uuid chunk_config_id FK
        text embedding_model
        int ord
        text text
        vector embedding
        tsvector tsv "generated"
    }
    test_sets {
        uuid test_set_id PK
        uuid project_id FK
        uuid document_set_id FK
        int version
        text status
        uuid parent_id FK
    }
    test_cases {
        uuid test_case_id PK
        uuid test_set_id FK
        text question
        text reference_answer
        text evidence
        text review_status
        bool in_ci_subset
    }
    setups {
        uuid setup_id PK
        uuid project_id FK
        text name
        jsonb config
        bool archived
    }
    runs {
        uuid run_id PK
        uuid test_set_id FK
        uuid_array setup_ids
        text status
        text trigger "ui, ci, cli"
        bigint token_budget
        jsonb snapshot
        jsonb summary
    }
    run_results {
        uuid result_id PK
        uuid run_id FK
        uuid setup_id FK
        uuid test_case_id FK
        text answer
        jsonb contexts
        jsonb scores
        int latency_ms
    }
    baselines {
        uuid project_id PK
        uuid setup_id PK
        uuid run_id FK
    }
    api_tokens {
        uuid token_id PK
        uuid project_id FK
        text token_hash "sha256, unique"
        text prefix
    }
    usage_events {
        uuid event_id PK
        text kind "embed, answer, judge, draft"
        text model
        bigint tokens
    }
    jobs {
        uuid job_id PK
        text kind
        uuid ref_id
        text status
    }
```

`indexes` has no row of its own for each chunk. Chunks belong to an index through the same three columns
(`document_set_id`, `chunk_config_id`, `embedding_model`), which is also how retrieval filters them.

## Tables

| Table | One row is… | Notes |
|---|---|---|
| `orgs` | a team (tenant) | `settings` holds `default_token_budget`, `monthly_token_limit` and `judge_model`. |
| `members` | a user in an org | Created on first sign-in: each new user gets a personal org as `owner`. |
| `org_secrets` | an encrypted secret | Today only `openai_api_key`. `hint` is the masked form shown in Settings. |
| `projects` | one document bot | `gate_config` defaults to floors hit rate 0.6 and MRR 0.4, `max_drop` 0.05, `ci_subset` 20. |
| `document_sets` | a batch of files | `source_type` is `upload`, `github` or `local` (the demo). `source_uri` is `github:owner/repo/path@ref` for linked folders. |
| `documents` | one file | Unique on `(document_set_id, filename)`. `text` stays `NULL` until the worker parses it. |
| `chunk_configs` | a `(chunk_size, overlap)` pair in a project | Created on demand by the ingest worker. Size must be between 64 and 8192 tokens. |
| `indexes` | a built index | Key `(document_set_id, chunk_config_id, embedding_model)`. |
| `chunks` | a passage | `embedding` has no fixed dimension; `tsv` is generated from `text` for keyword search. |
| `test_sets` | one version of an exam | `parent_id` links a new version to the frozen one it was copied from. |
| `test_cases` | one question | `origin` is `llm`, `manual` or `import`. `edited` turns true once a person changes the text. |
| `setups` | a recipe to compare | `config` is a `SetupConfig` (see [JSON columns](#json-columns)). |
| `runs` | one exam sitting | `subset` is set for CI runs. `jobs_total` and `jobs_done` count batches. |
| `run_results` | one setup's answer to one question | Unique on `(run_id, setup_id, test_case_id)`, which makes batch retries safe. |
| `baselines` | the reference run for one setup | Primary key `(project_id, setup_id)`: one baseline per setup. |
| `api_tokens` | a CI token | Only the SHA-256 hash is stored. `revoked_at` disables it. |
| `usage_events` | tokens spent by one job on one model | Feeds the 30-day usage table in Settings. |
| `jobs` | a queued background task | What a `202` response hands back. See the note under [Lifecycles](#jobs). |
| `schema_migrations` | an applied migration file | Not tenant data; no `org_id`. |

## Lifecycles

### Document sets and indexes

```mermaid
stateDiagram-v2
    [*] --> pending: upload or link
    pending --> indexing: ingest job starts
    indexing --> ready: every needed index built
    indexing --> failed: parse, embed or fetch error
    ready --> indexing: more files, reindex, or a setup with a new chunk size
    failed --> indexing: reindex
```

An index row goes `indexing` → `ready` or `failed`. A set is `ready` only after every index its project's setups
need is `ready`. A setup is runnable (`index_ready`) only when its chunk config and embedding model are `ready`
for every document set in the project.

### Test sets

```mermaid
stateDiagram-v2
    [*] --> drafting: POST /test-sets/draft
    [*] --> draft: POST /test-sets/import
    drafting --> draft: drafting job finishes
    drafting --> failed: no LLM, or no ready index
    draft --> frozen: POST /freeze (no pending questions)
    frozen --> [*]
    frozen --> draft: POST /new-version creates the next version as a new row
```

Questions can be edited, approved or deleted only while the set is `draft`. Freezing refuses while any question
is `pending`, and needs at least one approved question. If no approved question is flagged for CI, freezing flags
the first `ci_subset` approved questions by position.

### Questions

```mermaid
stateDiagram-v2
    [*] --> pending: drafted, imported or added
    pending --> approved
    pending --> deleted
    approved --> pending
    approved --> deleted
    deleted --> approved
    deleted --> pending
```

Deleted questions are kept (soft delete) so a reviewer can undo, but they are not copied into a new version.

### Runs

```mermaid
stateDiagram-v2
    [*] --> queued: POST /runs
    queued --> running: start_run splits into batches
    queued --> failed: no approved questions
    running --> budget_exceeded: tokens_used reached token_budget
    running --> completed: last batch finished
    running --> failed: every answer errored
    budget_exceeded --> [*]
    completed --> [*]
    failed --> [*]
```

`completed` and `budget_exceeded` runs both get a `summary`. The gate always fails a `budget_exceeded` run. Only a
`completed` run can become a baseline.

### Jobs

```mermaid
stateDiagram-v2
    [*] --> queued: route creates the job and returns 202
    queued --> running: worker picks it up
    running --> done
    running --> failed: error stored in jobs.error
```

Every kind follows these states: `ingest`, `index`, `draft` and `run`. A `run` job follows its run: `running`
when `start_run` splits it into batches, `done` when the run is `completed`, and `failed` (with the reason) when
the run is `failed` or `budget_exceeded`. `RunOut.job_id` gives the run's job id. Migration
`002_close_known_gaps.sql` brought older run jobs, which used to stay `queued`, up to date.

## Indexes and search

| Index | Purpose |
|---|---|
| `chunks_lookup_idx (document_set_id, chunk_config_id, embedding_model)` | Narrows every search to one index. |
| `chunks_tsv_idx` (GIN on `tsv`) | Keyword search with `to_tsquery('english', …)`. |
| `chunks_hnsw_1536` (HNSW, cosine) on `embedding::vector(1536)` where the model is `openai:text-embedding-3-small` | Vector search for the OpenAI model. |
| `chunks_hnsw_384` (HNSW, cosine) on `embedding::vector(384)` where the model is `local:BAAI/bge-small-en-v1.5` | Vector search for the local model. |
| `runs_project_idx (project_id, created_at DESC)` | Run history. |
| `run_results_run_idx (run_id, setup_id)` | Scoreboard and per-question results. |
| `test_cases_set_idx (test_set_id, position)` | Exam order. |

The vector query casts with the same expression as the partial index, so Postgres can use it
(`retrieval.py: vector_search`). Each transaction sets `hnsw.iterative_scan = strict_order`, so a filtered HNSW
scan keeps going until it has enough rows instead of returning too few.

A new embedding model with a new dimension needs its own partial HNSW index in a new migration, and an entry in
`EMBEDDING_DIMS`. See [Development guide](development.md#add-an-embedding-model).

## JSON columns

**`setups.config`** (`SetupConfig` in `schemas.py`):

```json
{
  "chunk_size": 512,
  "overlap": 64,
  "search_mode": "hybrid",
  "top_k": 5,
  "reranker": "flashrank:ms-marco-MiniLM-L-12-v2",
  "rerank_candidates": 20,
  "embedding_model": "local:BAAI/bge-small-en-v1.5",
  "answer_model": "local:extractive"
}
```

`search_mode` is `vector`, `keyword` or `hybrid`. `reranker` is `null` for no reranker.

**`projects.gate_config`**: `{"floors": {"hit_rate": 0.6, "mrr": 0.4}, "max_drop": 0.05, "ci_subset": 20}`.

**`runs.snapshot`**: what the run used, frozen at the time it started:

```json
{
  "test_set": {"test_set_id": "…", "name": "…", "version": 2, "n_questions": 81},
  "setups": {"<setup_id>": {"name": "A: Small chunks", "config": {"…": "…"}}},
  "judge_model": "openai:gpt-4o",
  "gate_config": {"…": "…"}
}
```

**`runs.summary`**: the scoreboard built by `evaluation/report.py: summarize`, with `quality_basis`, `setups`
(ranked rows with metric means, p50 and p95 latency, cost per question), `recommended_setup_id`, `recommendation`,
`insights`, `judge_model` and `n_questions`.

**`run_results.contexts`**: the retrieved passages in rank order, each with `chunk_id`, `document_id`, `text`,
`score`, `title`, `source_url`, `filename` and `relevant` (whether it contains the evidence quote).

**`run_results.scores`**: any of `hit_rate`, `mrr`, `answer_f1`, `context_recall`, `context_precision`,
`faithfulness`, `answer_relevancy`, plus `judge_errors` when a judge call failed. A missing metric is `null`,
never `0`.

## Changing the schema

1. Add a new file `backend/migrations/002_<what>.sql`. Never edit `001_init.sql` once it has been applied
   somewhere.
2. For a new tenant table, give it `org_id uuid NOT NULL REFERENCES orgs ON DELETE CASCADE`, then enable and
   force row-level security, create the `org_isolation` policy and grant it to `rag_app`. Copy the loop at the end
   of `001_init.sql`.
3. Run `make migrate`. Migrations run as the admin role under an advisory lock, and each file is recorded in
   `schema_migrations` so it runs once.
4. If a response model changed, update `schemas.py` and run `make gen-api` so the web app's types follow.
5. Add the table to `tests/test_tenant_isolation.py` if it holds tenant data.
