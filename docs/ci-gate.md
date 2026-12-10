# CI quality gate

Once a setup is chosen, the gate treats answer quality like a test suite: every pull request answers a fixed set
of reviewed questions, and the job fails when a metric falls below its floor or drops too far below the baseline.

- [How it fits together](#how-it-fits-together)
- [Setting it up](#setting-it-up)
- [The rules](#the-rules)
- [What the job prints](#what-the-job-prints)
- [Tuning](#tuning)
- [Troubleshooting](#troubleshooting)

## How it fits together

The action lives in [`.github/actions/rag-gate`](../.github/actions/rag-gate): `action.yml` (a composite action)
runs `gate.py`, which uses only Python's standard library so it works on any runner.

```mermaid
sequenceDiagram
    autonumber
    participant PR as Pull request
    participant GA as rag-gate (gate.py)
    participant API as RAG Benchmark API
    participant W as Eval worker

    PR->>GA: workflow runs (paths filter matched)
    GA->>API: POST /runs {project_id, trigger: ci, git_sha, git_ref}
    Note over API: subset = project gate_config.ci_subset (20)<br/>newest frozen test set, every active setup
    API-->>GA: 202 run (queued)
    API->>W: start_run, batches of 10
    loop every 5 s until completed, failed or budget_exceeded (timeout 20 min)
        GA->>API: GET /runs/{id}
        API-->>GA: status, jobs_done / jobs_total
    end
    GA->>API: POST /runs/{id}/gate
    API->>API: evaluate_gate(results, baselines, gate_config)
    API-->>GA: passed, reasons, checks, worst_questions, summary
    GA->>PR: job summary (scoreboard, reasons, worst questions)
    GA-->>PR: exit 0 passed, 1 failed, 2 could not run
```

The CI subset is fixed: questions flagged `in_ci_subset` come first, in exam order, so every pull request answers
the same questions and the comparison is fair. When a test set is frozen and no approved question is flagged,
the first 20 approved questions are flagged.

## Setting it up

```mermaid
flowchart LR
    a["Freeze a reviewed<br/>test set"] --> b["Run it and check<br/>the scoreboard"]
    b --> c["Set as baseline<br/>(Scoreboard page)"]
    c --> d["Settings → CI tokens:<br/>create a token for the project"]
    d --> e["Repository secret<br/>RAG_BENCHMARK_TOKEN"]
    e --> f["Repository variables<br/>API URL, project id, app URL"]
    f --> g["Add the workflow"]
```

1. Freeze a test set, run it, and on a good run's scoreboard choose **Set as baseline**. The baseline is stored
   per setup.
2. In **Settings → CI tokens**, create a token for the project. Copy it; it is shown once.
3. In the GitHub repository settings, add:
   - secret `RAG_BENCHMARK_TOKEN`: the token;
   - variable `RAG_BENCHMARK_API_URL`: the API's public URL (GitHub's runners must be able to reach it);
   - variable `RAG_BENCHMARK_PROJECT_ID`: the project id (from the app's address bar);
   - optional variable `RAG_BENCHMARK_APP_URL`: the web app's URL, so the summary links to the scoreboard.
4. Add a workflow. This repository's own example is
   [`.github/workflows/rag-gate.yml`](../.github/workflows/rag-gate.yml); it runs only when RAG code changes and
   skips quietly until `RAG_BENCHMARK_API_URL` is set.

```yaml
- uses: harsha-vardhan-dangeti/rag-benchmark/.github/actions/rag-gate@main
  with:
    api-url: ${{ vars.RAG_BENCHMARK_API_URL }}
    project-id: ${{ vars.RAG_BENCHMARK_PROJECT_ID }}
    api-token: ${{ secrets.RAG_BENCHMARK_TOKEN }}
    app-url: ${{ vars.RAG_BENCHMARK_APP_URL }}   # optional
    # subset: "20"            optional, overrides the project's ci_subset
    # timeout-minutes: "20"   optional
```

Outputs: `run-id` and `passed` (`"true"` or `"false"`).

## The rules

`backend/app/evaluation/gate.py: evaluate_gate()` checks each setup in the run separately.

```mermaid
flowchart TD
    A["Run results for one setup"] --> B["Mean of each metric that<br/>has a floor or is in the quality basis"]
    B --> C{"Every floored metric<br/>at or above its floor?"}
    C -->|no| F1["Fail: below the floor"]
    C -->|yes| D{"Baseline set<br/>for this setup?"}
    D -->|no| P1["Pass (floors only),<br/>noted in checks"]
    D -->|yes| E["Baseline means on the<br/>same questions the run answered"]
    E --> G{"Any metric more than<br/>max_drop below baseline?"}
    G -->|yes| F2["Fail: dropped from baseline"]
    G -->|no| P2["Pass"]
    F1 --> Z["Gate fails if any setup fails,<br/>or the run hit its token budget"]
    F2 --> Z
    P1 --> Y["Gate passes if every setup passes"]
    P2 --> Y
```

- **Floors** default to hit rate ≥ 0.6 and MRR ≥ 0.4 (`projects.gate_config.floors`). A floor on a metric the
  run did not produce (a judge metric in offline mode) is skipped.
- **Allowed drop** defaults to 0.05 (`max_drop`). The baseline is averaged over the same questions, so a
  20-question CI run is never compared with an 81-question average.
- **Budget.** A run that stopped at its token budget or at the org's monthly token limit always fails, with that
  as the first reason.
- **The baseline never moves by itself.** A passing pull request does not become the new baseline. Someone sets
  it on purpose after reviewing an improvement, so quality cannot slide down 0.04 at a time.

## What the job prints

The job summary has a pass or fail heading, the number of questions and the commit, a link to the scoreboard
(when `app-url` is set), each failure reason, the scoreboard table (rank, setup, quality, metrics, p95 latency),
and a collapsible list of the five lowest-scoring questions. Each reason is also emitted as a GitHub error
annotation.

## Tuning

Change `gate_config` with `PATCH /projects/{id}`:

```bash
curl -X PATCH $API/projects/$PROJECT -H "Authorization: Bearer $USER_JWT" -H 'content-type: application/json' \
  -d '{"gate_config": {"floors": {"hit_rate": 0.8, "mrr": 0.6, "faithfulness": 0.85}, "max_drop": 0.03, "ci_subset": 30}}'
```

Choose which questions are in the CI subset on the test set review screen, with each question's **Add to GitHub
check** button, before freezing. To change them later, create a new version, adjust them, freeze it, and set a new baseline from
a run of that version.

Every graded CI run costs tokens. In offline mode it costs nothing but still needs a reachable API and worker.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Could not reach …` (exit 2) | GitHub's runners cannot reach `api-url`. A laptop API on `localhost` is not reachable; host the API publicly. |
| `401 Unknown or revoked API token` | Wrong or revoked secret. Create a new token. |
| `409 No frozen test set` | Freeze a test set first. |
| `409 Indexes are still building` | Wait for indexing, or check the worker is running. |
| `did not finish within 20 minutes` | No worker is consuming the `eval` queue, or the run is large. Check the worker, or raise `timeout-minutes`. |
| `no baseline set for this setup; only floors were checked` | Not an error. Set a baseline to compare against. |
| Gate fails on a judge metric you never set | Judge metrics take part in baseline comparison when the run had a judge. Compare like with like: a baseline made offline cannot be compared on judge metrics. |
