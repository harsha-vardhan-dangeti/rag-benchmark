# Architecture

RAG Benchmark is a FastAPI backend with two background worker queues, a Postgres database with pgvector, and a
React single-page app. The API never waits on a model: anything slow is queued as a job, the API answers
`202 Accepted` with a job id, and the client polls.

- [System context](#system-context)
- [Containers](#containers)
- [Backend layers](#backend-layers)
- [Code map](#code-map)
- [How a slow request works](#how-a-slow-request-works)
- [Model calls and offline mode](#model-calls-and-offline-mode)
- [Cost and token metering](#cost-and-token-metering)
- [Design decisions](#design-decisions)
- [Known gaps](#known-gaps)

## System context

Who and what the system talks to.

```mermaid
flowchart TB
    user(["Team member<br/>(browser)"])
    ci(["GitHub Actions<br/>pull request job"])

    subgraph rbk["RAG Benchmark"]
        web["Web app<br/>React SPA"]
        api["API<br/>FastAPI"]
        workers["Workers<br/>RQ: ingest, eval"]
        db[("Postgres 17<br/>+ pgvector")]
        redis[("Redis<br/>job queues")]
        store[("File storage<br/>disk or S3")]
    end

    openai["OpenAI API<br/>(optional)"]
    hf["Hugging Face<br/>model downloads"]
    gh["GitHub<br/>public repos"]
    cog["Amazon Cognito<br/>(sign-in, optional)"]

    user --> web
    web -->|"JSON over HTTPS"| api
    ci -->|"rag-gate action<br/>Bearer rbk_ token"| api
    api --> db
    api -->|enqueue| redis
    api --> store
    redis --> workers
    workers --> db
    workers --> store
    workers -->|"model calls"| openai
    workers -->|"first use"| hf
    workers -->|"fetch files"| gh
    web -->|"sign in"| cog
    api -->|"verify ID token (JWKS)"| cog
```

With no OpenAI key, nothing leaves the machine except the one-time download of the two local models.

## Containers

The same code runs in three arrangements. See [Deployment](deployment.md) for the full steps.

```mermaid
flowchart LR
    subgraph dev["Local development (make api / worker / web)"]
        direction TB
        v["Vite dev server<br/>:5180"] --> a1["uvicorn app.main:app<br/>:8100"]
        a1 --> p1[("pgvector container<br/>:55432")]
        a1 --> r1[("redis container<br/>:56379")]
        r1 --> w1["python -m app.workers.run all"]
        w1 --> p1
        a1 --> d1[".data/storage<br/>.data/models"]
        w1 --> d1
    end
```

```mermaid
flowchart LR
    subgraph compose["docker compose --profile app up"]
        direction TB
        api2["api<br/>migrate, then uvicorn :8100"]
        iw["ingest-worker"]
        ew["eval-worker"]
        db2[("db: pgvector/pgvector:pg17")]
        rd2[("redis:7-alpine")]
        vol[("appdata volume<br/>/data/storage, /data/models")]
        api2 --> db2
        api2 --> rd2
        rd2 --> iw
        rd2 --> ew
        iw --> db2
        ew --> db2
        api2 --- vol
        iw --- vol
        ew --- vol
    end
```

```mermaid
flowchart LR
    browser(["Browser"]) --> cf["CloudFront<br/>HTTPS"]
    cf -->|"/ and /projects"| s3[("S3: landing page<br/>and app.html")]
    cf -->|"/api/*"| ec2["EC2: api, one worker for both queues,<br/>Postgres, Redis (Docker Compose)"]
    ec2 --> docs[("S3: documents")]
    ec2 -->|"nightly pg_dump"| bk[("S3: backups")]
    browser -->|"sign in"| cog["Cognito"]
```

In production on AWS ([`infra/`](../infra)), one CloudFront address serves the site from S3 and forwards `/api/*`
to the EC2 server, so the browser calls `/api` on the same origin. The server runs
[`infra/server/compose.yml`](../infra/server/compose.yml), not the root `docker-compose.yml`: the image comes
from ECR, one worker serves both queues to fit in 2 GB, and `deploy.sh` runs the migrations before starting the API. See [Deployment](deployment.md#the-aws-architecture).

## Backend layers

The backend is one Python package, `backend/app`. Requests come in through `api/`, slow work goes through
`jobqueue.py` to `workers/`, and both share the domain modules underneath.

```mermaid
flowchart TB
    subgraph entry["Entry points"]
        main["main.py<br/>FastAPI app, CORS, routers"]
        runpy["workers/run.py<br/>RQ SimpleWorker"]
        cli["scripts/demo.py<br/>make demo, make eval"]
    end

    subgraph http["HTTP layer: app/api"]
        projects["projects.py"]
        documents["documents.py"]
        test_sets["test_sets.py"]
        setups["setups.py"]
        runs["runs.py"]
        settings["settings.py"]
        demoapi["demo.py"]
        common["common.py<br/>get_project, get_owned"]
    end

    subgraph jobs["Background jobs: app/workers"]
        ingest["ingest.py<br/>parse, chunk, embed, index"]
        evaluate["evaluate.py<br/>draft, run, batch, finalize"]
    end

    subgraph domain["Domain"]
        rag["rag/<br/>parsing, chunking,<br/>retrieval, answer"]
        evalm["evaluation/<br/>metrics, judge,<br/>report, gate"]
        llm["llm/adapter.py<br/>embeddings, chat,<br/>tokens, prices"]
        presets["presets.py"]
        sources["sources.py<br/>GitHub folder fetch"]
    end

    subgraph infra["Infrastructure"]
        auth["auth.py<br/>Principal"]
        db["db.py<br/>tenant_tx, admin_tx"]
        jq["jobqueue.py<br/>enqueue, job rows"]
        keys["keys.py<br/>BYO key encryption"]
        storage["storage.py"]
        config["config.py<br/>Settings from .env"]
    end

    main --> http
    http --> auth
    http --> db
    http --> jq
    jq -->|"Redis or inline"| jobs
    runpy --> jobs
    cli --> jobs
    jobs --> rag
    jobs --> evalm
    jobs --> keys
    runs --> evalm
    rag --> llm
    evalm --> llm
    keys --> llm
    jobs --> db
    jobs --> storage
    documents --> storage
    projects --> presets
    setups --> presets
```

Rules the layers follow:

- **Routes never call a model.** They validate, write rows, create a `jobs` row and enqueue. The exceptions are
  cheap reads such as `POST /runs/{id}/gate`, which only computes over stored results.
- **Every tenant query runs inside `tenant_tx(org_id)`** (see [Auth and security](auth-and-security.md)). Only
  `auth.py` and `migrate.py` use the admin connection.
- **Every model call goes through `LLMClient`** in `llm/adapter.py`, so tokens and cost are counted in one place.
- **SQL is written by hand** through the helpers in `db.py` (`rows`, `one`, `scalar`, `execute`). There is no ORM.

## Code map

| Path | What it does |
|---|---|
| `backend/app/main.py` | Builds the FastAPI app, adds CORS from `CORS_ORIGINS`, mounts the routers, serves `/health`. |
| `backend/app/config.py` | `Settings` read from `.env`. Refuses to start outside dev mode without a real `APP_SECRET`. |
| `backend/app/db.py` | Two SQLAlchemy engines (app role and admin role), `tenant_tx`, query helpers, `vec_literal`. |
| `backend/app/migrate.py` | Applies `backend/migrations/*.sql` in order under an advisory lock; records them in `schema_migrations`. |
| `backend/app/auth.py` | Resolves the caller to a `Principal` from a Cognito ID token, a `rbk_` API token, or dev mode. |
| `backend/app/jobqueue.py` | RQ queues `ingest` and `eval`; `enqueue` (or inline with `INLINE_JOBS=true`); `jobs` table rows. |
| `backend/app/limits.py` | The monthly token limit: tokens used this UTC month, and whether the limit is used up. |
| `backend/app/keys.py` | Fernet encryption of bring-your-own OpenAI keys; `llm_for_org` picks the org's key or the server's. |
| `backend/app/storage.py` | Raw file storage: `LocalStorage` (disk) or `S3Storage`; object keys are `org/set/hash-name`. |
| `backend/app/sources.py` | Lists and downloads a public GitHub folder, then hands off to ingestion. |
| `backend/app/presets.py` | The four standard setups A–D, added to every new project. |
| `backend/app/demo.py` | Creates the Kubernetes example project from `data/` (used by `POST /demo` and `make demo`). |
| `backend/app/schemas.py` | Every Pydantic request and response model. The web app's types are generated from these. |
| `backend/app/api/*.py` | HTTP routes, one file per resource. See [API reference](api.md). |
| `backend/app/rag/parsing.py` | Markdown, HTML, PDF and text to clean text plus a title. |
| `backend/app/rag/chunking.py` | Token-based chunking that keeps paragraphs, code blocks and tables intact. |
| `backend/app/rag/retrieval.py` | Vector search, keyword search, reciprocal-rank fusion, FlashRank reranking. |
| `backend/app/rag/answer.py` | Answer prompt for OpenAI models, and the offline extractive answerer. |
| `backend/app/llm/adapter.py` | `LLMClient` (embed, chat, chat_json), token counting, prices, embedding dimensions. |
| `backend/app/evaluation/metrics.py` | Metrics that need no LLM: hit rate, MRR, answer F1, evidence matching. |
| `backend/app/evaluation/judge.py` | LLM-judge metrics after the RAGAS definitions, or the `ragas` library itself. |
| `backend/app/evaluation/report.py` | Scoreboard: per-setup means, percentiles, ranking, recommendation, insights. |
| `backend/app/evaluation/gate.py` | CI gate: metric floors and allowed drop from the baseline. |
| `backend/app/evaluation/compare.py` | Compare two setups of one run: groups shared questions by who passed (quality ≥ 0.5, no error), with evidence rank and per-setup figures. |
| `backend/app/workers/ingest.py` | Ingest job: parse pending files, work out the needed indexes, build each one. |
| `backend/app/workers/evaluate.py` | Drafting job, run start, per-batch evaluation, run finalisation. |
| `backend/app/workers/run.py` | Worker entry point: `python -m app.workers.run [ingest] [eval] [all]`. |
| `backend/migrations/001_init.sql` | The whole schema, the `rag_app` role and row-level security policies. |
| `backend/migrations/002_close_known_gaps.sql` | Limits document sources to the ones that work, and brings old run jobs in step with their runs. |
| `backend/scripts/demo.py` | `make demo` (seed) and `make eval` (run and print the scoreboard) without a worker. |
| `backend/scripts/validate_testset.py` | Checks every evidence quote in the demo exam against its source page. |
| `backend/tests/` | API loop, tenant isolation, database rules, metrics, chunking, gate, judge, and Cognito and S3 (without AWS) tests. |
| `web/src/main.tsx` | Routes and the TanStack Query client. |
| `web/src/api/` | Typed API client (`client.ts`), query hooks with polling (`hooks.ts`), generated `schema.d.ts`. |
| `web/src/pages/` | One component per screen. See [Web app](web-app.md). |
| `web/src/lib/progress.ts` | Works out which step of the journey a project is on and what to do next. |
| `landing/index.html` | The static marketing page, served at `/`. |
| `scripts/build-site.sh` | Builds the static site: landing page plus the app as `app.html`. |
| `docker-compose.yml` | Local Docker: Postgres and Redis for development (`make db`), or the whole backend (`make up`). |
| `infra/` | Terraform for AWS: VPC, EC2 with a data disk, S3, CloudFront, Cognito, ECR, IAM, Parameter Store, Budgets. `infra/functions/` holds the two CloudFront functions; `infra/server/` holds the server's Compose file, first-boot script, deploy script and backup script. |
| `.github/workflows/deploy.yml` | Deploys the backend image and the site to AWS on every push to `main`. |
| `.github/actions/rag-gate/` | The composite GitHub Action and its standard-library Python script. |
| `data/` | The Kubernetes demo pages (CC BY 4.0) and the 81-question exam. |

## How a slow request works

Uploading documents, drafting questions, adding a setup with a new chunk size and starting a run all follow the
same pattern.

```mermaid
sequenceDiagram
    autonumber
    participant W as Web app
    participant A as API
    participant P as Postgres
    participant R as Redis
    participant K as Worker

    W->>A: POST /projects/{id}/document-sets (files)
    A->>P: INSERT document_sets, documents, jobs (status queued)
    A->>R: enqueue ingest_document_set(org_id, set_id, job_id)
    A-->>W: 202 Accepted {job_id, id}
    R->>K: job
    K->>P: UPDATE jobs SET status = running
    K->>K: parse, chunk, embed
    K->>P: INSERT chunks, UPDATE indexes, document_sets
    K->>P: UPDATE jobs SET status = done
    loop every 3 s while status is pending or indexing
        W->>A: GET /projects/{id}/document-sets
        A->>P: SELECT
        A-->>W: status per set and per index
    end
```

The web app polls the resource itself (document set, test set, run) rather than `/jobs/{id}`, because the
resource carries the detail the screen shows. `GET /jobs/{id}` exists for scripts. Polling intervals live in
`web/src/api/hooks.ts` and stop as soon as the status is final.

With `INLINE_JOBS=true` the `enqueue` call runs the function in the same process. The tests and
`scripts/demo.py` use this so they need no Redis worker.

## Model calls and offline mode

Model names are `provider:name` strings. Defaults depend on whether an OpenAI key is available, either the org's
own key (saved in Settings) or `OPENAI_API_KEY` on the server.

| Role | With an OpenAI key | Offline (no key) | Override |
|---|---|---|---|
| Embeddings | `openai:text-embedding-3-small` (1536 dims) | `local:BAAI/bge-small-en-v1.5` via fastembed (384 dims) | `DEFAULT_EMBEDDING_MODEL` |
| Answers | `openai:gpt-4o-mini` | `local:extractive`, which picks the best-matching sentences | `DEFAULT_ANSWER_MODEL` |
| Judge | `openai:gpt-4o` | none, so only retrieval metrics are reported | `DEFAULT_JUDGE_MODEL`, or the org setting `judge_model` |
| Reranker | `flashrank:ms-marco-MiniLM-L-12-v2` on CPU | same | per setup (`reranker`) |
| Question drafting | the answer model | not available; import a test set instead | |

```mermaid
flowchart LR
    q{"Org key saved<br/>in Settings?"} -->|yes| org["Use the org's key"]
    q -->|no| s{"OPENAI_API_KEY<br/>on the server?"}
    s -->|yes| srv["Use the server key"]
    s -->|no| off["Offline mode:<br/>local models,<br/>retrieval metrics only"]
    org --> full["OpenAI defaults:<br/>embed, answer, judge, draft"]
    srv --> full
```

Local models load once per worker process and stay in memory. That is why `workers/run.py` uses RQ's
`SimpleWorker`, which does not fork per job. Forking also breaks the ONNX runtime on macOS.

A setup's models are copied into its `config` when it is created. Adding an OpenAI key later does not change
existing setups; add new ones (or the presets again) to compare.

## Cost and token metering

Every model call returns a `Usage(model, tokens_in, tokens_out)`. Price per million tokens comes from `PRICES` in
`llm/adapter.py`, and local models cost nothing. Usage is recorded in three places:

- `run_results.cost_usd` holds what the setup itself costs for one question: embedding the question plus writing
  the answer. `judge_cost_usd` holds the grading overhead, kept separate so it never inflates a setup's cost.
- `runs.tokens_used` and `runs.cost_usd` are summed after each batch. The run stops early with status
  `budget_exceeded` when `tokens_used` reaches `token_budget`.
- The org's optional **monthly token limit** (Settings) counts every `usage_events` row since the 1st of the
  month, UTC (`app/limits.py`). Once it is used up, `POST /runs` and drafting answer 409, and a running run stops
  at its next batch with status `budget_exceeded`. Indexing is never blocked, so a document set is never left
  half-indexed, but its tokens count. Local models record no tokens, so offline mode never reaches the limit.
- `usage_events` gets one row per `(kind, model)` per job, with `kind` one of `embed`, `answer`, `judge` or
  `draft`. Settings shows the last 30 days from this table.

The scoreboard reports cost in rupees using `USD_TO_INR` (default 84).

## Design decisions

| Decision | Why | Where |
|---|---|---|
| Tenant isolation in the database (forced row-level security), not in `WHERE` clauses | A forgotten filter cannot leak another team's data; the app role cannot bypass the policy | `001_init.sql`, `db.py`, `tests/test_tenant_isolation.py` |
| Runs use frozen test set versions only | Scores from two runs are comparable only if the questions are identical | `api/runs.py`, `api/test_sets.py` |
| Freezing needs every question approved or deleted | An unreviewed LLM draft would make the system grade itself with its own blind spots | `freeze` in `api/test_sets.py` |
| A snapshot of setups, test set version and judge model is stored on each run | Later edits to setups cannot change what an old run meant | `runs.snapshot` |
| Setups are archived, never deleted | Past runs stay explainable | `DELETE /setups/{id}` |
| A run is split into jobs of 10 questions per setup | Jobs retry independently, the budget is checked between batches, and work spreads across workers | `workers/evaluate.py` |
| A judge failure is a missing score, never a zero | A flaky judge call must not look like a bad answer | `evaluation/judge.py` |
| Retrieval metrics come from an evidence quote, not an LLM | Exact, free and repeatable; works offline | `evaluation/metrics.py` |
| A near-tie (within 0.01) goes to the cheaper or faster setup | A meaningless quality edge should not cost latency or money | `evaluation/report.py` |
| One HNSW index per embedding model, as a partial index on a cast | Models have different dimensions, and pgvector needs a fixed dimension per index | `001_init.sql`, `retrieval.py` |
| Re-uploads are skipped by content hash | Only changed files are re-chunked and re-embedded | `store_files` in `api/documents.py` |
| The CI baseline only moves when a person sets it | A slow slide in quality cannot ratchet the baseline down | `POST /projects/{id}/baselines` |

## Known gaps

These are true of the code today. Each is a place to be careful, not a hidden feature.

- Google Drive is not a document source. Upload files or link a public GitHub folder.
- Production runs on AWS (`infra/`, see [Deployment](deployment.md)). It is a single EC2 server, so a restart is a
  few minutes of downtime and database backups are nightly dumps.
- The LLM judge, drafting and OpenAI answering are tested against a fake client, not the OpenAI API.
- Migrations only go forward. There is no down-migration; schema changes are new numbered `.sql` files.
