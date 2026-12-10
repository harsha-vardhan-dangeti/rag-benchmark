# RAG Benchmark developer documentation

These pages explain how RAG Benchmark is built and how to run it. Every diagram is written in
[Mermaid](https://mermaid.js.org), so GitHub draws it in place and you can edit it as text in the same pull request
as the code it describes.

## Start here

| If you want to… | Read |
|---|---|
| Run the project on your machine for the first time | [Setup](setup.md) |
| Understand the whole system in ten minutes | [Architecture](architecture.md) |
| Find which file does what | [Architecture → Code map](architecture.md#code-map) |
| See the tables and how they relate | [Data model](data-model.md) |
| Follow a document from upload to search index | [Pipelines → Ingestion](pipelines.md#1-ingestion-documents-to-indexes) |
| Follow a question from the exam to a score | [Pipelines → Evaluation run](pipelines.md#4-evaluation-run) |
| Call the API, or add an endpoint | [API reference](api.md) |
| Change the web app | [Web app](web-app.md) |
| Understand sign-in, tenants and secrets | [Auth and security](auth-and-security.md) |
| Wire up the pull-request quality gate | [CI quality gate](ci-gate.md) |
| Deploy the site or the backend | [Deployment](deployment.md) |
| Run tests, regenerate types, add a setup or a model | [Development guide](development.md) |

## The product in one paragraph

A team building a document bot (a RAG system) uploads the documents the bot answers from. RAG Benchmark writes an
exam from those documents, a person reviews every question, and the exam is frozen as a version. Four retrieval
setups (small chunks, big chunks, hybrid search, hybrid search with a reranker) each answer every question. Each
answer is scored, and the setups are ranked on quality, latency and cost per question. The best one is
recommended, and the scoreboard shows example questions where it won and where it lost. After that, a GitHub
Action reruns a fixed 20-question subset on every pull request and fails the pull request when quality drops.

```mermaid
flowchart LR
    A["1. Add documents"] --> B["2. Review the exam"]
    B --> C["3. Choose setups"]
    C --> D["4. Run and read the scoreboard"]
    D -. optional .-> E["5. Guard the winner in CI"]
    E -. every pull request .-> D
```

## Words used throughout

| Term | Meaning in this codebase |
|---|---|
| **Org** | A tenant. Every row in the database belongs to exactly one org (`org_id`). |
| **Project** | One document bot being evaluated. It owns document sets, test sets, setups and runs. |
| **Document set** | A batch of files (uploaded, from a GitHub folder, or the bundled demo) that gets indexed together. |
| **Chunk config** | A `(chunk_size, overlap)` pair. Each distinct pair used by a setup gets its own index. |
| **Index** | The chunks and embeddings for one *document set × chunk config × embedding model*. |
| **Test set** | The exam: questions with a reference answer and an evidence quote. Versioned; runs use frozen versions only. |
| **Test case** | One question. `review_status` is `pending`, `approved` or `deleted`. |
| **CI subset** | A fixed group of approved questions (20 by default) that the CI gate answers. |
| **Setup** | A retrieval and answering recipe: chunking, search mode, `top_k`, reranker, embedding model, answer model. |
| **Run** | One frozen test set version answered by one or more setups, under a token budget. |
| **Baseline** | The run that a setup's later CI runs are compared against. Only a person moves it. |
| **Offline mode** | No OpenAI key: local embeddings, an extractive answerer, and retrieval-only metrics. |

## Keeping these docs true

The docs describe code that exists today, with file paths you can open. When you change behaviour that a page
describes (a status, an endpoint, a default, a step in a pipeline), update the page and its diagram in the same
pull request. If a diagram stops matching the code, the code wins: fix the diagram.
