# RAG Benchmark

**Upload your documents, and it tells you which RAG setup to ship.**

RAG Benchmark builds an exam from your own documents, has a person review it, and puts several retrieval setups
through it side by side: small chunks, big chunks, keyword + vector hybrid search, and hybrid search with a
reranker. It ranks them on quality, latency and cost per question, backs every claim with example questions,
and then guards the winner in CI with a GitHub Action that fails pull requests when quality drops.

> Setup C is 12% more accurate than A, but 1.3 s slower and costs ₹0.04 more per question.
> Here are the questions where it won, and the ones where it lost.

That sentence is the product.

---

## Why this exists

RAG systems fail quietly. A bot that retrieves the wrong passage still writes a fluent, confident answer, and
nobody notices until a user does. Meanwhile the choices that decide quality (chunk size, hybrid search, whether
a reranker is worth its latency, which model writes the answer) are usually made on feel: someone tries a few
questions, one setup "seems better", and it ships. The next change to the chunker or the model goes out with no
test that could have failed.

RAG Benchmark turns that into measurement. "It feels better" becomes "context recall went from 0.71 to 0.83, and
here are the eight questions that changed." And once a setup is chosen, quality gets the same protection unit
tests give code.

## Who it's for

- **Teams building a document bot** (HR policies, product docs, internal wikis, support articles) who have to
  choose a retrieval design and defend the choice.
- **Engineers changing a RAG pipeline** who want a pull request to fail when answers get worse, the same way it
  fails when a test breaks.
- **Companies that can't send internal documents to a third party.** Everything here runs on your own machine or
  in your own VPC, and it works fully offline with local models.

It is not for monitoring live traffic. See [How it compares](#how-it-compares).

## How it compares

LangSmith, Langfuse and Arize already anchor LLM observability and evaluation, and eval-first tools such as
Confident AI (built on DeepEval) compete too. They are broader, more mature products, and RAG Benchmark is not a
replacement for them. It does one narrower job end to end.

| | What it's built for | Where it's stronger than RAG Benchmark | What RAG Benchmark does differently |
|---|---|---|---|
| **LangSmith** | Tracing, datasets and experiments for LLM apps, close to the LangChain ecosystem | Production tracing, prompt iteration, team workflows, maturity | Ships the experiment itself: preset retrieval setups, an exam built from your documents, and a ranked recommendation |
| **Langfuse** | Open-source tracing, prompt management and evaluations | Self-hosting, observing live traffic, integrations | Focused on the before-launch decision and the CI gate, not on monitoring |
| **Arize** (Phoenix, AX) | Observability and evaluation for LLM and ML systems | Production analysis and monitoring at scale | Narrow scope: chunking, search mode and reranker trade-offs on one document set |
| **Confident AI / DeepEval** | Evaluation framework with many metrics, run like unit tests, plus a hosted platform | Breadth of metrics, test-style workflows in Python | Builds and indexes the retrieval setups for you, and puts a human review step in front of the exam |

With the broad platforms you get tracing and dashboards, but you still design the experiment: which setups, which
questions, which metrics, what counts as a regression. RAG Benchmark makes those choices for you, shows its
working, and leaves you to review the exam. If you need production tracing, user feedback or prompt management,
use one of the tools above alongside it.

---

## Results on the Kubernetes docs

The demo runs on 189 pages of the Kubernetes *Concepts* documentation with an 81-question exam. These numbers
come from a real run on a laptop (Apple Silicon, CPU only, no paid API calls):

| Rank | Setup | Quality | Hit rate | MRR | p95 latency |
|---|---|---|---|---|---|
| 1 | **D: Hybrid + rerank** (recommended) | **0.820** | 0.914 | 0.727 | 1.15 s |
| 2 | C: Hybrid search | 0.768 | 0.889 | 0.648 | 25 ms |
| 3 | A: Small chunks (512 tokens, vector) | 0.766 | 0.852 | 0.680 | 15 ms |
| 4 | B: Big chunks (1,024 tokens, vector) | 0.693 | 0.778 | 0.608 | 17 ms |

What it found:

- **Hybrid search finds more answers.** Adding keyword search to vector search at the same chunk size raised hit
  rate from 0.852 to 0.889. Exact identifiers such as `terminationGracePeriodSeconds` are where keyword search
  earns its place.
- **The reranker puts the right passage higher, at a price.** A cross-encoder over the top 20 candidates lifted
  MRR from 0.648 to 0.723 and cost about 1.1 s at p95 on CPU. Whether that is worth it depends on your latency
  budget, which is exactly the trade-off the scoreboard is there to show.
- **Big chunks lost on every metric.** Fewer, larger passages crowd out the one sentence that answers the question.
- **Every claim comes with counter-examples.** The scoreboard lists the questions where the winner did worse,
  too. For example, the reranker setup missed "What does an ExternalName Service map to?", which hybrid search
  alone got right.

**Read these numbers with their caveats:**

1. They come from **offline mode**: no OpenAI key, so quality is the mean of hit rate and MRR (did search find
   the passage that answers the question, and how near the top). Answers were written extractively and **not
   graded by an LLM judge**. Add a key and the same run reports context recall, context precision, faithfulness
   and answer relevancy.
2. The 81 questions were **drafted by an LLM** and every evidence quote was checked against its source by a script
   (`make validate`), but **no person has reviewed them yet**. To get the run above, the exam was approved and
   frozen automatically as a smoke test. The demo now has an unfrozen version 2 of the exam with all 81
   questions waiting for review.
3. Results on Kubernetes docs don't carry over to your documents. That is the point of running it on your own.

---

## Quick start

Needs Docker, [uv](https://docs.astral.sh/uv/), Python 3.12 or 3.13 and Node 22+.

```bash
make setup     # backend and web dependencies
make db        # Postgres with pgvector, and Redis, in Docker
make demo      # optional: preload the Kubernetes demo from the command line (about 2 minutes)
```

Then run these three, each in its own terminal:

```bash
make api       # http://localhost:8100  (OpenAPI docs at /docs)
make worker    # ingest and eval jobs
make web       # http://localhost:5180
```

The first screen offers two ways in: **Open the example** adds the Kubernetes project in one click (its questions
are ready to review while it indexes in the background), or **Start a project** with your own files. Inside a
project, the numbered tabs follow the four steps and a bar under them always names the next one. Every technical
term has a plain-language explanation behind its underline or **?** icon, and **Help** in the header lists them all.
The first time the app opens, a five-page tour explains what it is, what it helps you decide and how to use it;
replay it from **Help** or the link on the Projects page.

Or, from the command line:

```bash
make eval      # run the frozen exam over every setup and print the scoreboard
```

With no OpenAI key everything runs locally: `bge-small-en-v1.5` embeddings through fastembed, an extractive
answerer, and a FlashRank cross-encoder. Add a key in **Settings** (or `OPENAI_API_KEY` in `.env`) to draft
exams with an LLM, answer with OpenAI models and grade answers with an LLM judge.

To run the whole backend in Docker instead: `make up`.

### The CI gate

1. In **Settings → CI tokens**, create a token for the project and store it as the repository secret
   `RAG_BENCHMARK_TOKEN`.
2. Mark a reviewed run as the baseline on its scoreboard (**Set as baseline**).
3. Add a workflow that uses the action in [`.github/actions/rag-gate`](.github/actions/rag-gate)
   (an example is in [`.github/workflows/rag-gate.yml`](.github/workflows/rag-gate.yml)):

```yaml
- uses: your-org/rag-benchmark/.github/actions/rag-gate@main
  with:
    api-url: https://api.your-ragbench.example
    project-id: <project id>
    api-token: ${{ secrets.RAG_BENCHMARK_TOKEN }}
```

Each pull request answers the 20-question CI subset with every active setup. The job fails if any metric is
below its floor, or more than 0.05 below the baseline on the same 20 questions. The baseline only moves when
someone sets it on purpose. The job summary shows the scoreboard, the reasons for a failure and the
lowest-scoring questions.

---

## How it works

```
 web app (React) ──► FastAPI ──► Postgres + pgvector  (row-level security on org_id)
                        │            ▲
                        ▼            │
                     Redis ──► ingest worker  parse ▸ chunk ▸ embed ▸ HNSW + full-text index
                           └─► eval worker    retrieve ▸ answer ▸ grade ▸ summarize
```

- **API** (`backend/app/api`): FastAPI. Anything slow returns `202` with a job id; the web app polls.
- **Workers** (`backend/app/workers`): RQ queues `ingest` and `eval`. A run is split into batches of 10 questions
  per setup, the token budget is checked between batches, and the last batch writes the summary.
- **Database** (`backend/migrations`): Postgres 17 with pgvector. Chunks carry an HNSW index per embedding
  dimension and a generated `tsvector` for keyword search. Every table has `org_id` with forced row-level
  security, and the app connects as a role that cannot bypass it, so one team can never read another's
  documents, vectors or results (`tests/test_tenant_isolation.py`).
- **Retrieval** (`backend/app/rag/retrieval.py`): vector search, keyword search, reciprocal-rank fusion for
  hybrid, and an optional cross-encoder reranker.
- **Models** (`backend/app/llm/adapter.py`): one adapter for OpenAI and local models, with token counting and
  prices, so every run reports its cost.
- **Auth**: Amazon Cognito ID tokens for the web app, project-scoped API tokens (`rbk_…`, stored hashed) for CI, and a
  dev mode with no sign-in for local use.

### How answers are scored

| Metric | The question it answers | Needs an LLM judge |
|---|---|---|
| Context recall | Did search find the passages that support the reference answer? | Yes |
| Context precision | Were the useful passages ranked near the top? | Yes |
| Faithfulness | Does the answer stick to what the passages say? | Yes |
| Answer relevancy | Does the answer address the question? | Yes |
| Hit rate | Was the passage containing the evidence sentence in the top results? | No |
| MRR | How near the top was it? | No |
| Answer F1 | Word overlap between the answer and the reference answer | No |

The judge metrics follow the RAGAS definitions (`backend/app/evaluation/judge.py`); set `JUDGE_BACKEND=ragas`
to use the `ragas` library itself. The judge model is set separately from the answer model (by default gpt-4o
grades answers written by gpt-4o-mini), so you can keep a setup from grading its own answers. A judge call that fails is recorded as a missing score, never a zero.

A setup's **quality** is the mean of the judge metrics when a judge ran, and of hit rate and MRR otherwise. When
two setups are within 0.01 of each other, the cheaper or faster one is recommended. Cost per question covers
embedding the question and writing the answer; grading is reported separately.

---

## Limitations

- **The grader is an LLM.** LLM judges can be lenient, inconsistent between runs, and partial to long answers.
  Check a sample of the grades by hand.
- **The exam is only as good as its questions.** Reviewing 80 questions is the slowest part, and skipping it means
  the system grades itself with its own blind spots. That's why freezing a test set requires every question to be
  approved or deleted.
- **Every graded run costs money.** Each graded answer takes several judge calls, which is why the CI gate uses
  20 questions and every run has a token budget.
- **Results don't transfer between document sets.** "Hybrid search wins" on Kubernetes docs may not hold for
  legal contracts.
- **It tests before launch, not in production.** It doesn't watch live traffic.

What's built and what isn't:

- Google Drive folders are not supported yet; upload files or link a public GitHub folder.
- The LLM judge, LLM drafting and OpenAI answering are tested against a fake model, not against the OpenAI API.
  The numbers above are from offline mode.
- The AWS deployment (`infra/`: Terraform for CloudFront, S3, EC2, Cognito and more) is written and validated,
  but not yet applied to a real AWS account. Local development uses dev mode and disk storage.
- Pricing tiers on the landing page are a sketch. There are no payments.

---

## Documentation

Developer documentation, with architecture and flow diagrams, is in [`docs/`](docs/README.md):

- [Setup](docs/setup.md): from a fresh clone to a running app, plus troubleshooting
- [Architecture](docs/architecture.md): system context, containers, backend layers, code map, design decisions
- [Data model](docs/data-model.md): entity relationships, lifecycles, indexes, JSON columns
- [Pipelines](docs/pipelines.md): ingestion, chunking, retrieval, drafting, evaluation runs, scoring
- [API reference](docs/api.md), [Web app](docs/web-app.md), [Auth and security](docs/auth-and-security.md)
- [CI quality gate](docs/ci-gate.md), [Deployment](docs/deployment.md), [Development guide](docs/development.md)

## Repository layout

```
backend/            FastAPI app, workers, migrations, tests, demo scripts
  app/api/          HTTP routes
  app/rag/          parsing, chunking, retrieval, answering
  app/evaluation/   metrics, judge, scoreboard, CI gate
  app/workers/      ingest and eval jobs
web/                React app (Vite, TanStack Query, Tailwind, Recharts)
landing/            static landing page
data/               Kubernetes demo documents and exam (CC BY 4.0)
docs/               developer documentation and diagrams
infra/              Terraform for AWS, and the server's Compose file and deploy script
.github/actions/    the rag-gate GitHub Action
.github/workflows/  the GitHub check example and the AWS deploy
```

## Development

```bash
make test       # 21 backend tests, including the full HTTP loop and tenant isolation
make build      # type-check and build the web app
make gen-api    # regenerate the web app's API types after changing backend/app/schemas.py
make validate   # check every evidence quote in the demo exam against its source
```

Configuration lives in `.env` (see [`.env.example`](.env.example)) and `web/.env.local`
(see [`web/.env.example`](web/.env.example)). Outside dev mode the API refuses to start without a real
`APP_SECRET`, because it encrypts the OpenAI keys teams bring.

### Deploying to AWS

[`infra/`](infra) is Terraform for the whole production setup: CloudFront in front of an S3 site and an EC2 server
(API, worker, Postgres with pgvector and Redis in Docker, with nightly database dumps to S3), S3 for uploads,
Cognito for sign-in, ECR, IAM roles, Parameter Store and a budget alert. [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) deploys
every push to `main`, signing in to AWS with OIDC. Steps, costs and day-to-day tasks are in
[docs/deployment.md](docs/deployment.md).

## Credits

Demo documents: the [Kubernetes documentation](https://github.com/kubernetes/website), © The Kubernetes
Authors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [`data/README.md`](data/README.md).
