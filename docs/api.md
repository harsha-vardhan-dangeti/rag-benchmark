# API reference

The API is FastAPI on port 8100. With the API running, the interactive reference is at
[http://localhost:8100/docs](http://localhost:8100/docs) and the raw schema at `/openapi.json`. A copy of the
schema is checked in as [`web/openapi.json`](../web/openapi.json); the web app's TypeScript types are generated
from it.

This page covers what the generated reference does not: how requests are authenticated, which calls are
asynchronous, and the rules each endpoint enforces.

- [Conventions](#conventions)
- [Endpoints](#endpoints)
- [A full session with curl](#a-full-session-with-curl)
- [Adding an endpoint](#adding-an-endpoint)

## Conventions

**Authentication.** Send `Authorization: Bearer <token>`.

| Token | Who uses it | Can reach |
|---|---|---|
| none | anyone, when `AUTH_MODE=dev` | everything, as the dev user in their personal org |
| Cognito ID token | the web app, when `AUTH_MODE=cognito` | everything in the user's org |
| `rbk_…` API token | CI | only the project it was created for; never `/settings` or `POST /projects` |

`X-Org-Id: <uuid>` selects an org when a user belongs to several. Without it, the user's oldest membership is
used. See [Auth and security](auth-and-security.md).

**Asynchronous calls.** Endpoints that start background work answer `202 Accepted` with:

```json
{ "job_id": "…", "id": "<the document set or test set id>" }
```

Poll the resource named by `id` until its `status` is final, or poll `GET /jobs/{job_id}`. `POST /runs` also
answers `202`, with the full run including its `job_id`; poll `GET /runs/{run_id}` or the job.

**Errors.** Errors are FastAPI's `{"detail": "…"}` with a sentence meant for people. The web app shows `detail`
as is.

| Status | Meaning here |
|---|---|
| `401` | No session, an invalid JWT, or an unknown or revoked API token |
| `403` | An API token used outside its project, or a user who isn't a member of the requested org |
| `404` | Not found, or it belongs to another org (row-level security makes the two look the same) |
| `409` | The request is valid but the state does not allow it yet, such as freezing with questions still pending or running before indexes are ready |
| `413` | A file larger than 25 MB |
| `422` | Validation failed, or the file type is not supported |

## Endpoints

### Meta and account

| Method | Path | What it does |
|---|---|---|
| `GET` | `/health` | `{"status": "ok"}`. No auth. |
| `GET` | `/me` | The caller, their org and role, auth mode, whether the org is in offline mode, and the default embedding, answer and judge models. |
| `POST` | `/demo` | Create or reuse the Kubernetes example project and queue its indexing. Returns the project id. |

### Projects

| Method | Path | What it does |
|---|---|---|
| `GET` | `/projects` | List projects with counts, last run and the latest **verdict** (recommended setup and each setup's quality, preferring full runs over CI runs). |
| `POST` | `/projects` | Create a project. Adds setups A–D with the current default models. People only. |
| `GET` | `/projects/{id}` | One project. |
| `PATCH` | `/projects/{id}` | Rename, describe, or change `gate_config`. |
| `DELETE` | `/projects/{id}` | Delete the project and everything under it. People only. |
| `GET` | `/projects/{id}/history` | Quality and metric means per setup for the last 30 runs that have a summary, for the overview chart. |

### Documents

| Method | Path | What it does |
|---|---|---|
| `POST` | `/projects/{id}/document-sets` | Multipart upload: `name` and one or more `files`. **202**. |
| `POST` | `/projects/{id}/document-sets/github` | `{name, repo, path, ref, max_files}` for a public repository folder. **202**. |
| `POST` | `/document-sets/{id}/files` | Add or replace files; unchanged files are skipped. **202**. |
| `GET` | `/projects/{id}/document-sets` | Sets with status, document count and each index's status. |
| `GET` | `/document-sets/{id}` | One set with its documents. |
| `POST` | `/document-sets/{id}/reindex` | Build any missing indexes. **202**. |
| `GET` | `/documents/{id}` | One document's parsed text, title and source URL. |

### Test sets (the exam)

| Method | Path | What it does |
|---|---|---|
| `POST` | `/projects/{id}/test-sets/draft` | `{document_set_id, name, n_questions}`; needs an OpenAI key and a ready document set. **202**. |
| `POST` | `/projects/{id}/test-sets/import` | Import questions as drafts. Each case has `question`, `reference_answer`, `evidence`, optional `source_filename` and `in_ci_subset`. |
| `GET` | `/projects/{id}/test-sets` | Every version with review counts. |
| `GET` | `/test-sets/{id}` | One version with its questions and a source excerpt around each evidence quote. |
| `POST` | `/test-sets/{id}/test-cases` | `{question, reference_answer, evidence?, source_document_id?}`: add a question by hand (`origin: manual`). Draft sets only. |
| `PATCH` | `/test-cases/{id}` | Edit text, set `review_status`, or toggle `in_ci_subset`. Draft sets only. |
| `POST` | `/test-sets/{id}/approve-all` | Approve every pending question. Draft sets only. |
| `POST` | `/test-sets/{id}/freeze` | Lock the version. **409** while any question is pending. |
| `POST` | `/test-sets/{id}/new-version` | Copy into an editable draft with the next version number. |

### Setups

| Method | Path | What it does |
|---|---|---|
| `GET` | `/projects/{id}/setups` | Active setups with `index_ready`. `?include_archived=true` for all. |
| `POST` | `/projects/{id}/setups` | `{name, config}`. Queues indexing if its chunk size or model is new. |
| `POST` | `/projects/{id}/setups/presets` | Add A–D again with the current default models. |
| `DELETE` | `/setups/{id}` | Archive (never delete), so past runs stay explainable. |

### Runs, results and the gate

| Method | Path | What it does |
|---|---|---|
| `POST` | `/runs` | `{project_id, test_set_id?, setup_ids?, token_budget?, subset?, trigger, git_sha?, git_ref?}`. **202**. **409** when the monthly token limit is used up. |
| `GET` | `/projects/{id}/runs` | Newest first, `?limit=50`. |
| `GET` | `/runs/{id}` | Status, progress (`jobs_done` of `jobs_total`), tokens, cost, `job_id` and, once finished, `summary`. |
| `GET` | `/runs/{id}/results` | Per-question answers, passages and scores. Filters: `setup_id`, `test_case_id`, `failed_only`. Sort: `position`, `worst`, `best`, `slowest`. Paged with `limit` (max 500) and `offset`. |
| `GET` | `/runs/{id}/compare` | Two setups of one run, question by question. Query: `a`, `b` (setup ids), optional `group` (`only_a`, `only_b`, `both_fail`, `both_pass`), `limit` (max 500), `offset`. Always returns `summary` (counts per group over the questions both answered, and each setup's quality, p95 latency and cost per question); `items` holds the chosen group, empty without one. A question passes with no error and quality ≥ 0.5. 422 for the same setup twice or a setup with no results in the run. |
| `POST` | `/runs/{id}/gate` | Apply floors and baseline comparison to a finished run. Returns `passed`, `reasons`, `checks`, the 5 lowest-scoring questions and the summary. |
| `POST` | `/projects/{id}/baselines` | `{run_id, setup_ids?}`: make a completed run the baseline. |
| `GET` | `/projects/{id}/baselines` | Current baseline per setup. |
| `GET` | `/jobs/{id}` | A background job's status and error. |

### Settings (people only)

| Method | Path | What it does |
|---|---|---|
| `GET` | `/settings` | Org name, settings, masked key hint, whether the server has a key, and 30 days of usage. |
| `PUT` | `/settings` | `{default_token_budget, monthly_token_limit, judge_model}`. `GET` also returns `tokens_this_month`. |
| `PUT` | `/settings/keys/openai` | Save the org's own OpenAI key, encrypted. |
| `DELETE` | `/settings/keys/openai` | Remove it. |
| `GET` | `/settings/api-tokens` | CI tokens (prefix and last use only). |
| `POST` | `/settings/api-tokens` | `{project_id, name}`. The full token is returned **once**. |
| `DELETE` | `/settings/api-tokens/{id}` | Revoke. |

## A full session with curl

In dev mode no token is needed. Each step waits for the previous one.

```bash
API=http://localhost:8100

# 1. A project (comes with setups A-D)
PROJECT=$(curl -s -X POST $API/projects -H 'content-type: application/json' \
  -d '{"name":"HR bot","description":"Leave and pay questions"}' | jq -r .project_id)

# 2. Documents (202; poll until status is ready)
SET=$(curl -s -X POST $API/projects/$PROJECT/document-sets \
  -F name=Policies -F files=@handbook.pdf -F files=@leave.md | jq -r .id)
curl -s $API/document-sets/$SET | jq '{status, indexes: [.indexes[] | {chunk_size, status}]}'

# 3. An exam: import questions (or draft with an LLM), approve, freeze
TS=$(curl -s -X POST $API/projects/$PROJECT/test-sets/import -H 'content-type: application/json' -d '{
  "document_set_id":"'$SET'","name":"HR exam",
  "cases":[{"question":"How many days of annual leave do new staff get?",
            "reference_answer":"20 days.","evidence":"New employees receive 20 days of annual leave",
            "source_filename":"leave.md"}]}' | jq -r .test_set_id)
curl -s -X POST $API/test-sets/$TS/approve-all > /dev/null
curl -s -X POST $API/test-sets/$TS/freeze | jq .status

# 4. Run every active setup on the newest frozen exam, then read the scoreboard
RUN=$(curl -s -X POST $API/runs -H 'content-type: application/json' \
  -d '{"project_id":"'$PROJECT'"}' | jq -r .run_id)
curl -s $API/runs/$RUN | jq '{status, jobs_done, jobs_total}'
curl -s $API/runs/$RUN | jq '.summary.setups[] | {rank, name, quality, latency_p95_ms}'
```

## Adding an endpoint

1. Put the route in the file for its resource under `backend/app/api/`, or a new file whose router is added to
   the loop in `main.py`.
2. Take `p: Principal = Depends(get_principal)`, or `require_user` if CI tokens must not call it.
3. Do all database work inside `with tenant_tx(p.org_id) as conn:`. Load parents with `get_project(conn, p, id)`
   or `get_owned(...)`, which return 404 for other orgs and enforce an API token's project scope.
4. If it is slow (calls a model, reads many files), create a `jobs` row with `create_job`, enqueue the worker
   function on `INGEST` or `EVAL`, and return `Accepted` with status 202.
5. Declare request and response models in `schemas.py`, then run `make gen-api` and use the new types in
   `web/src/api/hooks.ts`.
6. Add a case to `backend/tests/test_api_flow.py`.
