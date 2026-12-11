# Pipelines

The four flows that do the real work: turning documents into search indexes, writing the exam, running it, and
turning the answers into a recommendation. Each section names the function to open.

- [1. Ingestion: documents to indexes](#1-ingestion-documents-to-indexes)
- [2. Retrieval](#2-retrieval)
- [3. Drafting the exam](#3-drafting-the-exam)
- [4. Evaluation run](#4-evaluation-run)
- [5. Scoring a single answer](#5-scoring-a-single-answer)
- [6. The scoreboard and the recommendation](#6-the-scoreboard-and-the-recommendation)

## 1. Ingestion: documents to indexes

Entry points: `POST /projects/{id}/document-sets` (upload), `POST /projects/{id}/document-sets/github` (public
GitHub folder), `POST /document-sets/{id}/files` (add files), `POST /document-sets/{id}/reindex`, saving a setup
with a new chunk size, and `POST /demo`.

```mermaid
sequenceDiagram
    autonumber
    participant API as API (documents.py)
    participant S as Storage
    participant DB as Postgres
    participant Q as Redis "ingest"
    participant W as Worker (ingest.py)
    participant M as Embedding model

    API->>API: check extension (.md .markdown .html .htm .pdf .txt) and size (25 MB)
    loop each file
        API->>DB: same filename and same sha256 already stored?
        alt unchanged
            API->>API: skip
        else new or changed
            API->>S: put org/set/hash-filename
            API->>DB: INSERT documents, or UPDATE it (text = NULL) and DELETE its chunks
        end
    end
    API->>DB: INSERT jobs (kind ingest)
    API->>Q: enqueue ingest_document_set
    Q->>W: run
    W->>DB: document_sets.status = indexing
    W->>S: get each document whose text is NULL
    W->>W: parse() to title + clean text
    W->>DB: UPDATE documents SET text, title
    W->>DB: needed_indexes(): one chunk config per distinct (size, overlap, model) in active setups
    loop each (chunk config, embedding model)
        W->>DB: indexes.status = indexing
        loop each document without chunks for this index
            W->>W: chunk_text(text, size, overlap, title)
            W->>M: embed passages (batches of 128)
            W->>DB: INSERT chunks (one transaction per document)
        end
        W->>DB: indexes.status = ready, n_chunks, n_tokens
        W->>DB: INSERT usage_events (embed)
    end
    W->>DB: document_sets.status = ready, jobs.status = done
```

Why it is shaped this way:

- **Content hash.** Uploading the same folder again only reprocesses files whose bytes changed.
- **One transaction per document.** If the job dies halfway, a retry (RQ retries ingest jobs twice, after 10 s
  and 60 s) picks up at the first document without chunks.
- **Indexes follow setups.** A project with setups A–D needs two chunk configs, 512/64 and 1024/128. Adding a
  setup with a new chunk size queues `index_project`, which builds only the missing index.
- **No setups yet?** The worker builds 512/64 and 1024/128 with the default embedding model.

### Parsing (`rag/parsing.py`)

| Type | What is kept | What is removed |
|---|---|---|
| Markdown | Body text, headings, tables, code; title from front matter, then the first `#` heading, then the filename | Front matter, Hugo shortcodes (glossary tooltips keep their text), HTML comments, link and image syntax (link text kept), inline HTML tags |
| HTML | Text with headings rewritten as `#` lines and table cells separated by a pipe character | `script`, `style`, `nav`, `footer`, `header`, `noscript`, `svg` |
| PDF | Text of each page, prefixed `[page N]` | Pages with no extractable text |
| Text | Everything, normalised | Trailing spaces, runs of blank lines |

### Chunking (`rag/chunking.py`)

Sizes are counted in `cl100k_base` tokens (tiktoken), whatever the embedding model.

```mermaid
flowchart TD
    A["Document text + title"] --> B["Split into blocks:<br/>paragraphs, headings start a new block,<br/>fenced code kept whole"]
    B --> C{"Block larger than<br/>chunk size minus title?"}
    C -->|no| E["Keep block"]
    C -->|"yes, a table"| D1["Split by rows,<br/>repeat the header in each part"]
    C -->|"yes, prose"| D2["Split by sentence<br/>(code: by line)"]
    D1 --> H["Still too big?<br/>hard split by tokens"]
    D2 --> H
    H --> E
    E --> F["Pack blocks greedily<br/>until the next would overflow"]
    F --> G["Emit chunk = title + blocks"]
    G --> I["Carry trailing blocks that fit<br/>in the overlap into the next chunk"]
    I --> F
```

Every chunk starts with the document title, so a passage pulled out of context still says what it is about.
Overlap is made of whole blocks, so a chunk never starts in the middle of a sentence because of overlap.

## 2. Retrieval

`rag/retrieval.py: retrieve()`. The same function serves every setup; the setup's `config` picks the path.

```mermaid
flowchart TD
    Q["Question"] --> M{"search_mode"}
    M -->|vector| V["vector_search<br/>pgvector cosine, HNSW"]
    M -->|keyword| K["keyword_search<br/>tsvector, terms OR-ed,<br/>ts_rank_cd"]
    M -->|hybrid| HV["vector_search<br/>pool = max(n, 4 x top_k)"]
    M -->|hybrid| HK["keyword_search<br/>same pool"]
    HV --> F["rrf_fuse<br/>score = sum of 1 / (60 + rank)"]
    HK --> F
    V --> R{"reranker set?"}
    K --> R
    F --> R
    R -->|"yes: take rerank_candidates (20)"| X["FlashRank cross-encoder<br/>ms-marco-MiniLM-L-12-v2, CPU"]
    R -->|no| T["first top_k"]
    X --> T2["best top_k by reranker score"]
    T --> OUT["Hits with text, score, title,<br/>source_url, filename"]
    T2 --> OUT
```

Details that matter when you change it:

- The vector query embeds the question with the setup's embedding model. For bge models, queries get the prefix
  `Represent this sentence for searching relevant passages: `; passages do not.
- Keyword queries OR the words of the question. AND-ing every word of a natural-language question matches almost
  nothing. Hyphenated and underscored identifiers become phrase queries (`a <-> b`).
- With a reranker, `n = max(top_k, rerank_candidates)` passages are fetched first, then cut to `top_k`.
- The reranker holds a lock because FlashRank's ONNX session is not safe to share across threads.

## 3. Drafting the exam

`POST /projects/{id}/test-sets/draft` queues `workers/evaluate.py: draft_test_set` on the `eval` queue. It needs an
OpenAI model; offline, import questions instead (`POST /projects/{id}/test-sets/import`), as the demo does.

```mermaid
flowchart TD
    A["Smallest-chunk ready index<br/>for the document set"] --> B["Chunks with 80 or more tokens"]
    B --> C["Group by document,<br/>sample at most 2 per document<br/>(seeded by test_set_id)"]
    C --> D["Shuffle"]
    D --> E["Ask the answer model, JSON mode:<br/>question, answer, evidence"]
    E --> F{"skip, empty, or evidence<br/>not found in the passage?"}
    F -->|yes| D
    F -->|no| G["INSERT test_case<br/>review_status pending<br/>in_ci_subset for the first 20"]
    G --> H{"n_questions reached?"}
    H -->|no| D
    H -->|yes| I["test_set.status = draft"]
```

The evidence check uses the same matcher as scoring (`evidence_in_chunk`), so every drafted question has a quote
that hit rate and MRR can find. Drafted questions are never approved automatically: a person reviews each one in
the web app before the set can be frozen.

## 4. Evaluation run

`POST /runs` validates everything up front, so a run that starts can finish:

- the test set is frozen (the newest frozen one if none is named);
- every chosen setup has a ready index;
- setups that use OpenAI models have a key;
- the org's monthly token limit, if set, is not used up;
- the budget comes from the request, else the org's `default_token_budget`, else 2,000,000 tokens;
- a CI run (`trigger: ci`) answers only the project's `ci_subset`.

It stores a `snapshot` of what will run and queues `start_run`.

```mermaid
sequenceDiagram
    autonumber
    participant API as API (runs.py)
    participant DB as Postgres
    participant Q as Redis "eval"
    participant W1 as Eval worker(s)

    API->>DB: INSERT runs (status queued, snapshot, token_budget)
    API->>Q: enqueue start_run
    Q->>W1: start_run
    W1->>DB: select approved cases (CI: flagged cases first, cut to subset)
    W1->>W1: batches = setups x chunks of 10 questions
    W1->>DB: status running, jobs_total = number of batches
    W1->>Q: enqueue eval_batch for each batch
    par one job per batch, any worker
        Q->>W1: eval_batch(setup, 10 question ids)
        W1->>DB: still running? below the run budget and the monthly limit?
        alt over a budget
            W1->>DB: status budget_exceeded
        else
            loop each question not already answered
                W1->>W1: embed question, retrieve, answer, score
                W1->>DB: INSERT run_results ON CONFLICT DO NOTHING
            end
            W1->>DB: tokens_used += batch tokens, cost_usd += batch cost
            W1->>DB: INSERT usage_events
        end
        W1->>DB: jobs_done = jobs_done + 1 (returning jobs_total)
    end
    W1->>W1: the batch that makes jobs_done = jobs_total calls finalize_run
    W1->>DB: SELECT ... FOR UPDATE, summarize(), status completed / failed / budget_exceeded
```

Failure handling:

- An error on one question is stored on that `run_results` row (`error`), and the batch moves on.
- An error that breaks a whole batch is appended to `runs.error`; the batch still counts as done so the run
  finishes.
- `eval_batch` jobs are not retried by RQ (`retries=0`). The unique key on `run_results` would make a retry safe,
  but a failed batch is reported rather than silently repeated.
- `finalize_run` locks the run row, so two batches finishing at once cannot both write a summary. It then sets
  the run's job to `done` or `failed`.
- If `start_run` itself fails, the run is finalised as `failed` with the reason, rather than left `queued`.
- A run is `failed` if every answer errored, `budget_exceeded` if the budget stopped it, otherwise `completed`.

## 5. Scoring a single answer

Inside `_eval_batch`, for one question and one setup:

```mermaid
flowchart LR
    Q["Question"] --> E["Embed question<br/>(vector or hybrid)"]
    E --> R["retrieve()"]
    R --> A["answer()<br/>OpenAI chat, or extractive"]
    A --> S1["Retrieval metrics<br/>from the evidence quote"]
    A --> S2["answer_f1<br/>vs the reference answer"]
    A --> J{"Judge model?"}
    J -->|yes| S3["LLM judge:<br/>context recall, context precision,<br/>faithfulness, answer relevancy"]
    J -->|no| N["Judge metrics stay null"]
    S1 --> ROW["run_results row:<br/>answer, contexts, scores,<br/>latency_ms, retrieval_ms,<br/>tokens, cost, judge cost"]
    S2 --> ROW
    S3 --> ROW
    N --> ROW
```

`latency_ms` covers embedding the question, retrieval and answering. It does not include judging.
`retrieval_ms` covers embedding and retrieval only.

| Metric | How it is computed | Needs an LLM |
|---|---|---|
| `hit_rate` | 1 if any retrieved passage contains the evidence quote, else 0 | No |
| `mrr` | 1 / rank of the first passage containing the quote, 0 if none | No |
| `answer_f1` | SQuAD-style token F1 between the answer and the reference answer | No |
| `context_recall` | Share of reference-answer sentences the passages support | Yes |
| `context_precision` | Mean precision@k over the ranks of passages judged useful | Yes |
| `faithfulness` | Share of the answer's claims the passages support; `null` for "I don't know" | Yes |
| `answer_relevancy` | Mean cosine similarity between the question and 3 questions generated from the answer; 0 if the answer is noncommittal | Yes |

"Contains the evidence quote" (`metrics.py: evidence_in_chunk`) ignores case and punctuation, and also accepts a
contiguous run of at least 60% of the quote's words (minimum 5), because a chunk boundary can cut a quote in two.

The judge runs each metric separately. If one call fails, that metric is `null` and its error goes into
`scores.judge_errors`; the other metrics are kept. Set `JUDGE_BACKEND=ragas` to use the `ragas` library instead of
the built-in implementation.

## 6. The scoreboard and the recommendation

`evaluation/report.py: summarize()` runs once, in `finalize_run`, and the result is stored in `runs.summary`.

```mermaid
flowchart TD
    A["All run_results"] --> B{"Any judge metric<br/>present?"}
    B -->|yes| C["quality basis =<br/>the 4 judge metrics"]
    B -->|no| D["quality basis =<br/>hit_rate and mrr"]
    C --> E["Per setup: mean of each metric,<br/>quality = mean of basis means,<br/>p50 / p95 latency, cost per question"]
    D --> E
    E --> F["Rank: quality desc,<br/>then p95 latency, then cost"]
    F --> G["Best quality"]
    G --> H{"Other setups within 0.01?"}
    H -->|no| I["Recommend the best"]
    H -->|yes| J["Recommend the cheapest,<br/>then fastest, of the tied ones"]
    I --> K["Insights vs every other setup:<br/>% quality difference, latency and cost deltas,<br/>3 questions it won, 3 it lost"]
    J --> K
```

The insight sentences read like "D: Hybrid + rerank scores 7% higher than C: Hybrid search (0.820 vs 0.768), but is
1.13 s slower at p95". The
example questions are the ones where the two setups' per-question quality differs most, in each direction, so
every claim comes with evidence and counter-evidence.
