# Setup

From a fresh clone to a running app with the Kubernetes example, in about fifteen minutes. Everything runs on
your machine and needs no API key.

- [Prerequisites](#prerequisites)
- [First run](#first-run)
- [Check it works](#check-it-works)
- [Ports and processes](#ports-and-processes)
- [Optional: OpenAI](#optional-openai)
- [Optional: everything in Docker](#optional-everything-in-docker)
- [Optional: sign-in with Cognito](#optional-sign-in-with-cognito)
- [Day-to-day commands](#day-to-day-commands)
- [Troubleshooting](#troubleshooting)

## Prerequisites

| Tool | Version | Check |
|---|---|---|
| Docker (Desktop, OrbStack or Colima) | with Compose v2 | `docker compose version` |
| [uv](https://docs.astral.sh/uv/) | recent | `uv --version` |
| Python | 3.12 or 3.13 (uv can install it) | `uv python list` |
| Node.js | 22 or newer | `node --version` |
| make, git | any | |

About 2 GB of disk: Docker images, Python and Node packages, and the two local models (downloaded on first use).

## First run

```mermaid
flowchart TD
    A["git clone"] --> B["make setup<br/>uv sync + npm install"]
    B --> C["cp .env.example .env<br/>(defaults work)"]
    C --> D["make db<br/>Postgres + Redis in Docker"]
    D --> E["make migrate"]
    E --> F1["Terminal 1: make api"]
    E --> F2["Terminal 2: make worker"]
    E --> F3["Terminal 3: make web"]
    F1 --> G["Open localhost:5180"]
    F2 --> G
    F3 --> G
    G --> H["Tour, then Open the example"]
```

```bash
git clone https://github.com/harsha-vardhan-dangeti/rag-benchmark.git
cd rag-benchmark
make setup                  # backend: uv sync; web: npm install
cp .env.example .env        # every value has a working local default
cp web/.env.example web/.env.local
make db                     # Postgres 17 + pgvector on :55432, Redis on :56379
make migrate                # creates the schema, the rag_app role and row-level security
```

Then start three processes, each in its own terminal:

```bash
make api       # http://localhost:8100, reloads on code changes
```

```bash
make worker    # one worker for both the ingest and eval queues
```

```bash
make web       # http://localhost:5180
```

Open [http://localhost:5180](http://localhost:5180). The first visit shows a five-page tour. On its last page,
choose **Open the example**: it creates the Kubernetes project, stores 189 pages and imports 81 drafted questions.
Indexing runs in the worker and takes a few minutes on a laptop, the first time longer while the local embedding
model and reranker download. You can start reviewing questions while it runs.

Prefer the command line? `make demo` does the same seeding without the web app or a worker, and `make eval` runs
the frozen exam over every setup and prints the scoreboard.

## Check it works

```bash
curl -s localhost:8100/health              # {"status":"ok"}
curl -s localhost:8100/me | python3 -m json.tool   # dev user, offline_mode: true without a key
make test                                  # 21 backend tests (needs make db)
make build                                 # type-check and build the web app
```

In the app, the example project's **Documents** tab should reach "ready" for two indexes (512 and 1,024 tokens).

## Ports and processes

| Port | Process | Started by |
|---|---|---|
| 5180 | Vite dev server (web app) | `make web` |
| 8100 | FastAPI (`/docs` for the interactive reference) | `make api` |
| 55432 | Postgres 17 with pgvector (`postgres` / `postgres`, database `ragbench`) | `make db` |
| 56379 | Redis 7 | `make db` |
| 8080 | Landing page (`landing/`) | `make landing` |

Local files the app writes, both ignored by git:

- `.data/storage/`: uploaded files, as `org_id/document_set_id/hash-filename`.
- `.data/models/`: the fastembed, FlashRank and tiktoken caches.

To connect to the database directly:

```bash
docker compose exec db psql -U postgres ragbench
```

As `postgres` you see every org's rows. To see what the app sees, connect as `rag_app` and set an org:
`SELECT set_config('app.org_id', '<org uuid>', false);`

## Optional: OpenAI

Add a key in the app (**Settings → OpenAI key**) or set `OPENAI_API_KEY` in `.env` and restart the API and worker.
With a key:

- new setups use `text-embedding-3-small` and `gpt-4o-mini`;
- **Draft questions** works (it writes an exam from your documents);
- runs are graded by `gpt-4o`, and the scoreboard adds context recall, context precision, faithfulness and answer
  relevancy.

Existing setups keep their models. To compare with OpenAI models, add setups on the **Setups** tab (**Add setup**
preselects the new default models), or add all four standard setups at once with
`POST /projects/{id}/setups/presets`, then let the new indexes build. Every run has a token budget (2,000,000 tokens by default, changeable in
Settings). You can also set a monthly token limit for the whole team, and Settings shows the last 30 days of
spending.

## Optional: everything in Docker

```bash
make up      # db, redis, api, ingest-worker, eval-worker
make web     # the web app still runs from source
make down    # stop
```

The API container applies migrations on start. Its files live in the `appdata` volume, not `.data/`.

## Optional: sign-in with Cognito

Local development normally runs without sign-in. To try the real sign-in against the AWS user pool (after
[First-time setup](deployment.md#first-time-setup) has created it):

1. In `.env`: `AUTH_MODE=cognito`, `AWS_REGION`, `COGNITO_USER_POOL_ID` and `COGNITO_CLIENT_ID` (from
   `terraform output` and the Cognito console), and an `APP_SECRET` of 32 or more random characters
   (`python -c "import secrets; print(secrets.token_urlsafe(32))"`).
2. In `web/.env.local`: `VITE_COGNITO_REGION` and `VITE_COGNITO_CLIENT_ID`.
3. Restart the API and the web app. Signed-out visitors now see `/login`; each new user gets their own org.

To store uploads in S3 locally too, set `STORAGE_BACKEND=s3` and `S3_BUCKET`, and sign the AWS CLI in
(`AWS_PROFILE`) with access to that bucket.

## Day-to-day commands

| Command | What it does |
|---|---|
| `make help` | List every target |
| `make api` / `make worker` / `make web` | Run the three processes |
| `make migrate` | Apply new files in `backend/migrations/` |
| `make test` | Backend tests |
| `make build` | Type-check and build the web app |
| `make gen-api` | Regenerate the web app's API types after changing `schemas.py` |
| `make validate` | Check every evidence quote in the demo exam against its source page |
| `make demo` / `make eval` | Seed the demo / run it, from the command line |
| `make landing` | Serve the landing page on :8080 |
| `make up` / `make down` | Whole backend in Docker |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `make db` hangs or fails | Docker isn't running, or ports 55432 / 56379 are taken. `docker compose ps`, then free the port. |
| API exits with "Set APP_SECRET…" | `AUTH_MODE` is not `dev`. Set `APP_SECRET`, or go back to `AUTH_MODE=dev`. |
| The web app says the request failed | The API isn't running, or its `CORS_ORIGINS` doesn't include the page's origin. Check `curl localhost:8100/health`. |
| Documents stay "Indexing" forever | No worker is running. Start `make worker` and watch its output. |
| Model download fails with 401 | A stale `HF_TOKEN` in your shell. The app sets `HF_HUB_DISABLE_IMPLICIT_TOKEN=1`; if it still fails, `unset HF_TOKEN` before `make worker`. |
| Worker crashes on macOS when forking | Use `make worker`; it runs RQ's `SimpleWorker`, which does not fork. |
| "Indexes are still building for: …" when starting a run | Wait for the Setups tab to show every setup as ready. |
| "No frozen test set" | Review every question (approve or delete), then **Freeze** on the Questions tab. |
| "Drafting questions needs an LLM" | Offline mode cannot draft. Add an OpenAI key, or import questions. |
| Port 5180 already in use | Vite uses a strict port. Stop the other process; the API's CORS default expects 5180. |
| Tests fail to connect | `make test` needs `make db` first; it migrates before running. |
| Need a clean slate | `docker compose down -v` drops the database volume; delete `.data/storage` for uploads. This deletes all local data. |
