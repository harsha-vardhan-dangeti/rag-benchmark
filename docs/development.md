# Development guide

How to test changes and how to make the common ones safely. Read [Architecture](architecture.md) first if you
haven't.

- [Tests](#tests)
- [Checks before a pull request](#checks-before-a-pull-request)
- [Recipes](#recipes)
  - [Add a setup preset](#add-a-setup-preset)
  - [Add a search mode or change retrieval](#add-a-search-mode-or-change-retrieval)
  - [Add an embedding model](#add-an-embedding-model)
  - [Add a chat model or provider](#add-a-chat-model-or-provider)
  - [Add a metric](#add-a-metric)
  - [Support a new file type](#support-a-new-file-type)
  - [Add a document source](#add-a-document-source)
  - [Change the database schema](#change-the-database-schema)
- [Conventions](#conventions)

## Tests

```bash
make db      # the tests need Postgres
make test    # migrates, then runs pytest in backend/
```

| File | What it proves |
|---|---|
| `tests/test_api_flow.py` | The whole product loop over HTTP: create a project (with 4 presets), upload Markdown and HTML, index, import an exam, review, freeze, run, read the scoreboard, set a baseline, create a CI token, call the gate with it, and check the token cannot reach another project. Also: each run's job follows the run, and the monthly token limit stops a running run and refuses new runs and drafting. |
| `tests/test_tenant_isolation.py` | Row-level security: another org sees nothing, cannot update or delete, cannot insert into your org, and no org context sees no rows. |
| `tests/test_metrics_and_chunking.py` | Evidence matching across formatting and chunk boundaries, hit rate, MRR, answer F1, chunk size and overlap, table splitting with headers, RRF and keyword queries, scoreboard ranking and backed claims. |
| `tests/test_schema_rules.py` | Rules the database enforces itself, such as the allowed document sources. |
| `tests/test_gate_and_judge.py` | Gate floors and baseline drops, same-question baseline comparison, the built-in judge against the RAGAS definitions (with a fake model), and a judge failure becoming a missing score. |

How the test environment is set up (`tests/conftest.py`):

- each session uses a new dev user, so it gets its own org and never sees your local data;
- `INLINE_JOBS=true`, so ingest and eval jobs run inside the test, without Redis;
- `OPENAI_API_KEY` is empty, so everything runs on the local models and no test can spend money;
- uploads go to a temporary folder, and the session deletes its orgs at the end.

The first run downloads the local embedding model and reranker into `.data/models`, so it is slower.

The LLM judge and drafting are tested with fake clients that return canned JSON. Nothing in the suite calls
OpenAI. If you change prompts, try them against the real API by hand with a small budget.

## Checks before a pull request

```bash
make test              # backend
make build             # web: tsc -b and vite build
cd web && npm run lint # oxlint
make validate          # only if you touched data/k8s_testset.json or data/k8s-docs
```

If you changed `backend/app/schemas.py` or a route signature, run `make gen-api` and commit `web/openapi.json` and
`web/src/api/schema.d.ts` too.

If you changed behaviour that a page in `docs/` describes, update that page and its diagram in the same pull
request.

## Recipes

### Add a setup preset

Presets are added to every new project and by `POST /projects/{id}/setups/presets`.

1. Add an entry to `preset_setups()` in `backend/app/presets.py`. Names start with a letter and a colon
   (`"E: …"`): the web app shows the letter as the setup's badge.
2. If it uses a new `(chunk_size, overlap)`, nothing else is needed: the ingest worker creates the chunk config and
   builds the index the first time a project with that setup indexes.
3. Update the counts in `tests/test_api_flow.py` (it expects 4 presets) and the README's description.

### Add a search mode or change retrieval

1. `SearchMode` in `schemas.py` lists the allowed values.
2. Add the branch in `retrieve()` in `backend/app/rag/retrieval.py`. Return `Hit` objects in rank order, at most
   `top_k` (or `rerank_candidates` when a reranker follows).
3. If the mode needs the query embedding, add it to the check in `workers/evaluate.py: _eval_batch`
   (`if cfg["search_mode"] in ("vector", "hybrid")`).
4. Add the option to the Add setup form in `web/src/pages/Setups.tsx`, and a glossary entry for it.
5. Add a test next to `test_rrf_and_tsquery`.

### Add an embedding model

```mermaid
flowchart LR
    A["EMBEDDING_DIMS<br/>and PRICES<br/>(llm/adapter.py)"] --> B["New migration:<br/>partial HNSW index<br/>for its dimension"]
    B --> C["embed() branch,<br/>if it is a new provider"]
    C --> D["Model list in<br/>Setups.tsx"]
    D --> E["make migrate,<br/>add a setup, let it index"]
```

1. Add the model's dimension to `EMBEDDING_DIMS`, and its price to `PRICES` (USD per million tokens), in
   `backend/app/llm/adapter.py`.
2. Add a migration with a partial HNSW index for it, copying the pattern in `001_init.sql`:

   ```sql
   CREATE INDEX chunks_hnsw_3072 ON chunks USING hnsw ((embedding::vector(3072)) vector_cosine_ops)
     WHERE embedding_model = 'openai:text-embedding-3-large';
   ```

   Without it, search still works but scans every chunk. pgvector's HNSW supports up to 2,000 dimensions for
   `vector`, so for larger models use a `halfvec` cast in both the index and `vector_search`.
3. For a local model, fastembed must support it. For a new provider, add a branch to `LLMClient.embed`.
4. Add it to the embedding model choices in `web/src/pages/Setups.tsx`.

### Add a chat model or provider

- **Another OpenAI model:** add its price to `PRICES`, and it can be used as an answer, judge or drafting model
  (`openai:<name>`). Without a price its cost shows as zero.
- **An OpenAI-compatible endpoint** (Azure, a local server): set `OPENAI_BASE_URL`.
- **A new provider:** add a branch to `LLMClient.chat` that returns `(text, Usage(model, tokens_in, tokens_out))`,
  and to `answer()` in `rag/answer.py`, which currently sends anything that is not `local` to `chat`. Then
  update the `startswith("openai:")` key check in `create_run` (`api/runs.py`) and the drafting check in
  `draft_test_set`.

### Add a metric

1. Compute it per question in `workers/evaluate.py: _eval_batch` and put it in `scores`. Use `None` for "could
   not be measured", never `0`.
2. Add it to `ALL_METRICS` and `METRIC_LABELS` in `evaluation/report.py`. If it should count toward quality, add
   it to `JUDGE_METRICS` or `RETRIEVAL_METRICS`, which form the quality basis.
3. Add its label to `METRIC_LABELS` and `METRIC_ORDER` in `web/src/lib/format.ts`, a plain-language entry to
   `GLOSSARY` in `web/src/lib/glossary.ts`, and its label to `LABELS` in `.github/actions/rag-gate/gate.py`.
4. Old runs will not have it. The scoreboard and the gate already skip metrics a run lacks.

### Support a new file type

1. Add the extension to `SUPPORTED_EXTENSIONS` and a branch to `parse()` in `backend/app/rag/parsing.py`. Return
   a title and text with headings on their own lines (as `#` lines) and blank lines between paragraphs, so the
   chunker can keep blocks intact.
2. Update the accepted types in the upload control in `web/src/pages/Documents.tsx`.
3. Add a small file of that type to `test_api_flow.py`.

### Add a document source

GitHub folders show the pattern (`backend/app/sources.py`):

1. A route in `api/documents.py` creates the `document_sets` row with its `source_type` and `source_uri`, creates
   a job and enqueues a fetch function on the `ingest` queue.
2. The fetch function downloads files and calls `store_files(conn, org_id, set_id, [(filename, bytes, url)])`,
   which handles hashing, storage and change detection, then calls `ingest_document_set`.
3. On failure, set the document set to `failed` with a readable `error`, and fail the job.
4. `source_type` is constrained in the schema (`upload`, `github`, `local`) and in `DocumentSetOut`; a new value
   needs a migration that replaces `document_sets_source_type_check`, as `002_close_known_gaps.sql` does.

### Change the database schema

See [Data model → Changing the schema](data-model.md#changing-the-schema). In short: a new numbered `.sql` file,
row-level security on any new tenant table, `make migrate`, then `make gen-api` if responses changed.

## Conventions

- **SQL by hand**, through `rows`, `one`, `scalar` and `execute` in `db.py`, with named parameters. Pass dicts
  for `jsonb` columns; the helpers serialise them. Cast arrays and JSON explicitly in SQL
  (`CAST(:ids AS uuid[])`, `CAST(:c AS jsonb)`).
- **Every tenant query inside `tenant_tx`.** Load parent rows with `get_project` or `get_owned` so 404s and token
  scope are handled for you.
- **Errors are sentences for people.** `HTTPException(409, "Approve at least one question before freezing.")`
  appears in the web app as is. Say what is wrong and what to do.
- **Slow work goes to a worker** and the route returns 202 with an id. Workers record their own failures on the
  row the user is looking at (`status = 'failed'`, `error = …`) so the screen can explain it.
- **Missing is not zero.** A metric that could not be computed is `None`/`null` everywhere.
- **Docstrings explain why.** Most modules open with a paragraph on what they do and the trade-off they make; keep
  that up when you add one.
- **Commit messages** describe the change in plain words ("Add a halfvec index for 3072-dimension models"), one
  change per commit.
