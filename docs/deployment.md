# Deployment

Two separate things get deployed: the **website** (static: landing page plus the web app) and the **backend**
(API, workers, Postgres with pgvector, Redis). Today only the website is hosted, on Vercel. The backend runs on
the developer's machine.

- [What runs where today](#what-runs-where-today)
- [The website on Vercel](#the-website-on-vercel)
- [The backend with Docker Compose](#the-backend-with-docker-compose)
- [Making the hosted app work for everyone](#making-the-hosted-app-work-for-everyone)
- [Environment variables](#environment-variables)

## What runs where today

```mermaid
flowchart LR
    subgraph gh["GitHub: harsha-vardhan-dangeti/rag-benchmark"]
        main["main branch"]
    end
    subgraph vercel["Vercel project rag-benchmark"]
        build["Build:<br/>npm --prefix web ci<br/>sh scripts/build-site.sh"]
        site["Static site<br/>rag-benchmark-chi.vercel.app"]
    end
    subgraph mac["Developer's Mac"]
        api["API :8100"]
        worker["Worker"]
        pg[("Postgres :55432")]
        rd[("Redis :56379")]
    end
    main -->|"push triggers a production deploy"| build --> site
    browser(["Browser"]) -->|"/ and /projects"| site
    browser -->|"API calls to http://localhost:8100"| api
    api --> pg
    api --> rd
    rd --> worker
    worker --> pg
```

Every push to `main` deploys the website to production automatically, because the Vercel project is connected to
the GitHub repository. Pull requests get preview deployments.

## The website on Vercel

[`vercel.json`](../vercel.json) sets no framework, installs the web app's dependencies, runs the build script and
serves the `site/` folder. [`.vercelignore`](../.vercelignore) keeps the backend, data and secrets out of the
upload.

```mermaid
flowchart TD
    A["npm --prefix web ci"] --> B["scripts/build-site.sh"]
    B --> C["npm --prefix web run build<br/>(tsc -b, vite build → web/dist)"]
    C --> D["copy web/dist → site/"]
    D --> E["rename site/index.html → site/app.html"]
    E --> F["copy landing/index.html and favicon.svg → site/"]
    F --> G["rewrite http://localhost:5180 links<br/>in the landing page to /projects"]
    G --> H["Vercel serves site/"]
```

| Path | Served file |
|---|---|
| `/` | `index.html`: the landing page |
| `/projects`, `/projects/*`, `/settings`, `/login` | `app.html`: the web app (rewrites in `vercel.json`) |
| `/assets/*`, `/favicon.svg` | Static files from the build |

When you add a top-level route to the web app, add a rewrite for it to `vercel.json`, or a hard refresh on that
page returns 404.

To deploy by hand (not normally needed):

```bash
vercel deploy --prod      # from the repo root; uses .vercel/project.json
```

To try the exact production build locally:

```bash
sh scripts/build-site.sh
python3 -m http.server 8090 --directory site    # then open http://localhost:8090
```

The local server does not apply the rewrites, so open `/app.html` for the app.

## The backend with Docker Compose

[`docker-compose.yml`](../docker-compose.yml) has two levels:

```bash
docker compose up -d --wait db redis       # data services only (what make db runs)
docker compose --profile app up -d --build # plus api, ingest-worker and eval-worker (make up)
```

```mermaid
flowchart TB
    subgraph compose["Compose project"]
        db[("db<br/>pgvector/pgvector:pg17<br/>host :55432")]
        redis[("redis<br/>redis:7-alpine<br/>host :56379")]
        api["api (profile app)<br/>python -m app.migrate,<br/>then uvicorn :8100"]
        iw["ingest-worker (profile app)<br/>app.workers.run ingest"]
        ew["eval-worker (profile app)<br/>app.workers.run eval"]
        pgdata[("volume pgdata")]
        appdata[("volume appdata<br/>/data/storage<br/>/data/models")]
    end
    api --> db
    api --> redis
    iw --> db
    ew --> db
    redis --> iw
    redis --> ew
    db --- pgdata
    api --- appdata
    iw --- appdata
    ew --- appdata
```

- One image (`backend/Dockerfile`, Python 3.12 slim with uv) serves all three app containers; the `command` picks
  the role. It runs as an unprivileged user.
- The api container applies migrations before starting, so a fresh database is ready on the first `up`.
- All three share the `appdata` volume: uploads written by the API are read by the ingest worker, and downloaded
  models are cached once.
- `.env` is passed to every app container; the compose file overrides the database, Redis and storage paths so
  they point inside the compose network.
- Scale evaluation by running more eval workers: `docker compose --profile app up -d --scale eval-worker=3`.
  Batches are independent jobs, so they spread across workers.

## Making the hosted app work for everyone

The hosted app calls `http://localhost:8100`, so it only works on a machine running the API. To make it work for
anyone:

```mermaid
flowchart LR
    browser(["Browser"]) --> site["Vercel site"]
    browser -->|"VITE_API_URL=https://api.example.com"| api["API (container host)"]
    ci(["GitHub Actions"]) --> api
    api --> pg[("Managed Postgres<br/>with pgvector")]
    api --> rd[("Managed Redis")]
    rd --> wk["Workers<br/>ingest + eval"]
    wk --> pg
    api --> st[("Supabase Storage")]
    wk --> st
    browser -->|"sign in"| auth["Supabase Auth"]
```

1. Run the API and the workers from `backend/Dockerfile` on a container host that keeps processes running (the
   workers are long-lived and hold models in memory).
2. Use Postgres 17 with the `vector` extension (for example Supabase Postgres) and a Redis instance.
3. Set the backend's environment as in the [production checklist](auth-and-security.md#production-checklist).
   Run `python -m app.migrate` once as the admin role.
4. Add the Vercel site's origin to `CORS_ORIGINS`.
5. In the Vercel project settings, set `VITE_API_URL`, `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`, then
   redeploy (they are read at build time).

## Environment variables

### Backend (`.env` in the repository root)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://rag_app:rag_app@localhost:55432/ragbench` | App role, subject to row-level security |
| `ADMIN_DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:55432/ragbench` | Owner role: migrations and auth lookups |
| `REDIS_URL` | `redis://localhost:56379/0` | Job queues |
| `AUTH_MODE` | `dev` | `dev` (no sign-in) or `supabase` |
| `SUPABASE_URL` | empty | JWKS for JWT verification, and Storage |
| `SUPABASE_JWT_SECRET` | empty | Only for HS256-signed projects |
| `DEV_USER_ID`, `DEV_USER_EMAIL` | `dev-user`, `dev@localhost` | The dev-mode identity |
| `APP_SECRET` | a public development value | Encrypts BYO keys; must be 32+ random characters outside dev |
| `STORAGE_BACKEND` | `local` | `local` (disk) or `supabase` |
| `STORAGE_DIR` | `.data/storage` | Local uploads |
| `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET` | empty, `documents` | Supabase Storage |
| `MODEL_CACHE_DIR` | `.data/models` | fastembed, FlashRank and tiktoken caches |
| `OPENAI_API_KEY` | empty | Server-wide key; empty means offline mode unless an org saves its own |
| `OPENAI_BASE_URL` | empty | An OpenAI-compatible endpoint |
| `DEFAULT_EMBEDDING_MODEL`, `DEFAULT_ANSWER_MODEL`, `DEFAULT_JUDGE_MODEL` | empty | `provider:name` overrides |
| `JUDGE_BACKEND` | `builtin` | `builtin` or `ragas` (needs `uv sync --extra ragas`) |
| `USD_TO_INR` | `84` | Cost display |
| `DEFAULT_TOKEN_BUDGET` | `2000000` | Fallback run budget |
| `CORS_ORIGINS` | `http://localhost:5180,http://127.0.0.1:5180` | Comma-separated allowed origins |
| `INLINE_JOBS` | `false` | Run jobs in-process instead of Redis (tests, scripts) |

### Web app (`web/.env.local`, or Vercel project settings)

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_URL` | `http://localhost:8100` | API base URL, baked into the build |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | empty | Turn on sign-in |
