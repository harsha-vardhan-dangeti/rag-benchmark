# Compare two setups, question by question

Status: proposed, 2026-12-29. Size: a small change (one endpoint, one scoreboard section).

## Why

Real teams use RAG Benchmark to choose a setup. Near the end they are usually choosing between two (for example
"C: Hybrid search" and "D: Hybrid + rerank") and need to know whether the better one is worth its latency and
cost. The scoreboard shows at most three example questions per insight. This feature shows every question where
the two setups disagree, with the evidence behind each answer, so the team can judge the trade-off themselves.

## Goals

- Pick two setups of one run and see every question grouped by outcome:
  only A passed, only B passed, both failed, both passed.
- For each question, see both setups side by side: answer, retrieved passages with the evidence passage marked,
  the rank where the evidence was found, quality, latency and cost.
- One summary line: how many questions B fixes and breaks relative to A, and the latency and cost difference.

## Non-goals

- Comparing across runs. The endpoint is shaped so a second run can be added later; the UI does one run.
- New metrics or re-scoring. It uses the scores the run already stored.
- Comparing more than two setups at once.

## Anti-goals

- Counting noise as a change. A question only moves between groups when it crosses the pass mark; a score going
  from 0.80 to 0.78 is not a "break".
- Disagreeing with the scoreboard. The same quality basis and pass mark are used, so numbers match.

## Approaches considered

1. **Server endpoint (chosen).** `GET /runs/{run_id}/compare` groups in Python beside the existing scoring code
   (`app/evaluation/report.py`), returns the summary and one group at a time. Testable with the existing pytest
   suite, reusable by CI and the CLI, and extendable to two runs.
2. Diff in the browser from the existing results endpoint. No backend change, but duplicates the quality logic,
   is capped at 500 results, and cannot be reused by CI.
3. Precompute every setup pair when a run finishes. Stores far more than anyone reads (n·(n−1)/2 pairs).

The user handed the how to Claude; option 1 is Claude's call.

## Design

### API

`GET /runs/{run_id}/compare?a={setup_id}&b={setup_id}&group={group}&limit=50&offset=0`

- Same auth and tenant rules as `GET /runs/{run_id}/results`. 404 if the run is not the caller's; 422 if `a == b`
  or either setup has no results in the run.
- Quality per question uses `quality_basis` over all of the run's results and `question_quality`, exactly as the
  results endpoint and scoreboard do.
- **Pass** means no error and quality ≥ 0.5 (the existing `failed_only` rule). A question with no quality (no
  scores) counts as failed.
- Only questions both setups answered are compared (a run still in progress compares what exists).
- `group` is one of `only_a`, `only_b`, `both_fail`, `both_pass`; omitted means no items, summary only.
- Items in a group are sorted by the size of the quality difference (largest first), then question position.

Response:

```json
{
  "summary": {
    "compared": 81,
    "counts": {"only_a": 2, "only_b": 9, "both_fail": 5, "both_pass": 65},
    "a": {"setup_id": "…", "name": "C: Hybrid search", "quality": 0.768, "p95_latency_ms": 25, "cost_usd_per_q": 0.0001},
    "b": {"setup_id": "…", "name": "D: Hybrid + rerank", "quality": 0.820, "p95_latency_ms": 1150, "cost_usd_per_q": 0.0006}
  },
  "group": "only_b",
  "total": 9,
  "items": [
    {
      "test_case_id": "…", "position": 12, "question": "…", "reference_answer": "…", "evidence": "…",
      "a": {"answer": "…", "contexts": [{"text": "…", "relevant": false, "…": "…"}], "evidence_rank": null,
            "quality": 0.31, "scores": {}, "latency_ms": 22, "cost_usd": 0.0001, "error": null},
      "b": {"…": "same fields"}
    }
  ]
}
```

- `evidence_rank` is the 1-based position of the first stored context with `relevant: true`; `null` when none is
  relevant. When the question has no evidence quote, the UI says "no evidence quote" instead of "not found".
- Summary quality, p95 latency and cost per question are computed over the compared questions only, with the
  same helpers the scoreboard uses where they exist.

### Web app

- A **Compare two setups** section on the run's scoreboard (`web/src/pages/Scoreboard.tsx`), below the board.
- Two selects. Defaults: A = the runner-up, B = the recommended setup. A swap button.
- The summary line, for example: "D fixes 9 · breaks 2 · both fail 5 · both pass 65 · +1.1 s p95 · +₹0.04 per
  question". Cost is shown in rupees, like the rest of the scoreboard.
- Four collapsible groups with their counts. "Only B passed" and "Only A passed" open by default; the others load
  when opened (one request per group, paged at 50 with "show more").
- Each question row: question text, then two columns (A | B), each showing evidence rank ("evidence at #1",
  "evidence not in top 5"), quality, latency. Expanding the row shows the reference answer, both answers and both
  passage lists with the evidence passage highlighted.
- Each insight example on the scoreboard links into the section with that pair selected and the question expanded
  (URL query `?a=…&b=…&q=…` so the view can be shared).
- Explanations use the app's existing `Explain` help pattern for "pass mark" and "evidence rank".

### Tests

- Backend (pytest, `backend/tests`): grouping and pass rule (including errors and missing quality), sorting,
  `evidence_rank`, summary counts, 422 on `a == b`, and tenant isolation (another org's run is 404).
- Web: `npm run build` type-checks; the existing suite has no component tests, so none are added.

### Docs

- `docs/api.md`: the new endpoint. `docs/web-app.md`: the new section.

## Left to the builder

Exact copy, layout and styling within the existing design system; how the expanded row lays out passages on
narrow screens; the hook name in the web app's API layer.
