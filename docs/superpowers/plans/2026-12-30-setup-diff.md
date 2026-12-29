# Compare Two Setups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a team pick two setups of one run and see every question grouped by outcome, side by side, with the evidence behind each answer.

**Architecture:** A pure function in `backend/app/evaluation/compare.py` groups one run's results for two setups, reusing `quality_basis`, `question_quality` and `percentile` from `report.py`. A new `GET /runs/{run_id}/compare` route in `backend/app/api/runs.py` loads the run's results and returns a summary plus one group, paged. The web app adds a `useCompare` hook and a `CompareSetups` component on the scoreboard; insight examples link into it.

**Tech Stack:** FastAPI + Pydantic, Postgres (psycopg via `app.db`), pytest; React + TypeScript, TanStack Query, openapi-fetch, Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-29-setup-diff-design.md`

## Global Constraints

- Pass mark: a question passes when it has no error and quality ≥ 0.5 (the existing `failed_only` rule in `read_results`). No quality counts as failed.
- Quality per question: `question_quality(scores, quality_basis(all results of the run))`, exactly as `read_results` does.
- Groups, in this order and spelling: `only_a`, `only_b`, `both_fail`, `both_pass`.
- Only questions both setups answered are compared.
- Within a group: sort by `abs(quality_a − quality_b)` descending (missing quality counts as 0), then `position` ascending.
- Paging: `limit` 1–500, default 50; `offset` ≥ 0.
- Costs shown in the UI in rupees with `inr()` from `web/src/lib/format.ts`; latency with `ms()`.
- One run only; no cross-run comparison in this plan.

## Review Focus

- A setup archived or renamed after the run: names come from the run's `snapshot.setups`, so the comparison still shows the names used at run time. Test in Task 2.
- A run without a judge (offline mode): the basis is `hit_rate` and `mrr`, and grouping must still work. Test in Task 1.
- A question with no evidence quote: stored contexts have `relevant: null`, so `evidence_rank` is `null` and the UI says "no evidence quote", not "not found". Test in Task 1; UI copy in Task 3.
- A run still in progress: one setup has answered a question the other hasn't. That question is left out and `compared` counts only shared questions. Test in Task 1.
- A shared link whose `a`/`b` are not setups of this run: the UI falls back to the defaults instead of showing an error. Manual check in Task 3.

---

### Task 1: Grouping logic

**Files:**
- Create: `backend/app/evaluation/compare.py`
- Test: `backend/tests/test_compare.py`

**Interfaces:**
- Consumes: `quality_basis(results) -> list[str]`, `question_quality(scores, basis) -> float | None`, `percentile(values, p) -> float | None` from `app/evaluation/report.py`.
- Produces:
  - `PASS_MARK: float = 0.5`
  - `GROUPS: tuple[str, ...] = ("only_a", "only_b", "both_fail", "both_pass")`
  - `evidence_rank(contexts: list[dict]) -> int | None`: 1-based index of the first context with `relevant is True`, else `None`.
  - `compare_setups(results: list[dict], a: str, b: str) -> dict` where `results` are all of the run's result rows (each with `setup_id`, `test_case_id`, `position`, `question`, `reference_answer`, `evidence`, `answer`, `contexts`, `scores`, `latency_ms`, `cost_usd` as float, `error`). Returns:
    ```
    {"compared": int,
     "counts": {group: int for group in GROUPS},
     "a": {"quality": float | None, "p95_latency_ms": int | None, "cost_usd_per_q": float | None},
     "b": {...same},
     "groups": {group: [item, ...] for group in GROUPS}}
    ```
    `item = {"test_case_id", "position", "question", "reference_answer", "evidence", "a": side, "b": side}`, `side = {"answer", "contexts", "evidence_rank", "quality", "scores", "latency_ms", "cost_usd", "error"}`. Setup ids are compared as `str`.
    Stats are over compared questions only: `quality` is the mean, over basis metrics present, of each metric's mean (the `summarize` formula), rounded to 4; `p95_latency_ms` is `round(percentile(latencies, 95))`; `cost_usd_per_q` is the mean `cost_usd`, rounded to 6.

- [ ] **Step 1: Write the failing tests**

Helper: `_res(setup, q, pos, hr, mrr, contexts=None, error=None, latency=10, cost=0.0)` building a result row with `scores={"hit_rate": hr, "mrr": mrr}` (retrieval-only, so the basis is offline mode).

```python
def test_groups_by_pass_mark():
    rs = [_res("A", "q1", 1, 1, 1), _res("B", "q1", 1, 0, 0),      # only_a
          _res("A", "q2", 2, 0, 0), _res("B", "q2", 2, 1, 1),      # only_b
          _res("A", "q3", 3, 0, 0), _res("B", "q3", 3, 0, 0),      # both_fail
          _res("A", "q4", 4, 1, 0.5), _res("B", "q4", 4, 1, 1)]    # both_pass (0.75 vs 1.0)
    out = compare_setups(rs, "A", "B")
    assert out["counts"] == {"only_a": 1, "only_b": 1, "both_fail": 1, "both_pass": 1}
    assert [i["test_case_id"] for i in out["groups"]["only_b"]] == ["q2"]

def test_exactly_half_passes_and_error_fails():
    rs = [_res("A", "q1", 1, 1, 0), _res("B", "q1", 1, 1, 0, error="timeout")]
    assert compare_setups(rs, "A", "B")["counts"]["only_a"] == 1   # 0.5 passes; error fails

def test_missing_scores_count_as_failed():
    rs = [_res("A", "q1", 1, None, None), _res("B", "q1", 1, 1, 1)]
    assert compare_setups(rs, "A", "B")["counts"]["only_b"] == 1

def test_only_shared_questions_are_compared():
    rs = [_res("A", "q1", 1, 1, 1), _res("B", "q1", 1, 1, 1), _res("A", "q2", 2, 1, 1)]
    out = compare_setups(rs, "A", "B")
    assert out["compared"] == 1 and sum(out["counts"].values()) == 1

def test_sorted_by_quality_gap_then_position():
    rs = [_res("A", "q1", 1, 1, 0.6), _res("B", "q1", 1, 0, 0),   # gap 0.8
          _res("A", "q2", 2, 1, 1), _res("B", "q2", 2, 0, 0),     # gap 1.0
          _res("A", "q3", 3, 1, 1), _res("B", "q3", 3, 0, 0)]     # gap 1.0
    assert [i["test_case_id"] for i in compare_setups(rs, "A", "B")["groups"]["only_a"]] == ["q2", "q3", "q1"]

def test_evidence_rank():
    assert evidence_rank([{"relevant": False}, {"relevant": True}, {"relevant": True}]) == 2
    assert evidence_rank([{"relevant": False}]) is None
    assert evidence_rank([{"relevant": None}, {"relevant": None}]) is None   # no evidence quote

def test_stats_cover_compared_questions_only():
    rs = [_res("A", "q1", 1, 1, 1, latency=100, cost=0.002), _res("B", "q1", 1, 0, 0, latency=300),
          _res("A", "q2", 2, 0, 0, latency=999)]   # q2 not shared: excluded
    out = compare_setups(rs, "A", "B")
    assert out["a"] == {"quality": 1.0, "p95_latency_ms": 100, "cost_usd_per_q": 0.002}
    assert out["b"]["quality"] == 0.0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose up -d db redis && cd backend && uv run pytest tests/test_compare.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.evaluation.compare'`

- [ ] **Step 3: Implement `evidence_rank` and `compare_setups` in `backend/app/evaluation/compare.py`**

Compute the basis once over all `results`, index each setup's rows by `str(test_case_id)`, and walk the shared ids in `position` order before sorting each group.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd backend && uv run pytest tests/test_compare.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/evaluation/compare.py backend/tests/test_compare.py
git commit -m "Group two setups' results by pass/fail for the comparison view"
```

---

### Task 2: The compare endpoint

**Files:**
- Modify: `backend/app/schemas.py` (after `ResultsPage`)
- Modify: `backend/app/api/runs.py` (new route after `read_results`)
- Modify: `docs/api.md` (runs table: one row for the new route)
- Test: `backend/tests/test_compare_api.py`

**Interfaces:**
- Consumes: `compare_setups`, `GROUPS` from Task 1; `get_owned`, `tenant_tx`, `rows` as `read_results` uses them.
- Produces (schemas, names exact):
  - `CompareSide`: `answer: str | None`, `contexts: list[dict[str, Any]]`, `evidence_rank: int | None`, `quality: float | None`, `scores: dict[str, Any]`, `latency_ms: int | None`, `cost_usd: float`, `error: str | None`
  - `CompareItem`: `test_case_id: UUID`, `position: int`, `question: str`, `reference_answer: str`, `evidence: str | None`, `a: CompareSide`, `b: CompareSide`
  - `CompareSetupStats`: `setup_id: UUID`, `name: str`, `quality: float | None`, `p95_latency_ms: int | None`, `cost_usd_per_q: float | None`, `cost_inr_per_q: float | None` (`round(cost_usd_per_q * settings.usd_to_inr, 4)`; the web app has no exchange rate)
  - `CompareSummary`: `compared: int`, `counts: dict[str, int]`, `a: CompareSetupStats`, `b: CompareSetupStats`
  - `CompareOut`: `summary: CompareSummary`, `group: Literal["only_a", "only_b", "both_fail", "both_pass"] | None`, `total: int`, `items: list[CompareItem]`
  - Route: `GET /runs/{run_id}/compare?a={uuid}&b={uuid}&group=&limit=50&offset=0` → `CompareOut`. `group` omitted → `items == []`, `total == 0`. 404 when the run is not the caller's (via `get_owned`); 422 with detail `"Pick two different setups."` when `a == b`; 422 with detail `"That setup has no results in this run."` when either has none. Names come from `run["snapshot"]["setups"][setup_id]["name"]`.

- [ ] **Step 1: Write the failing tests**

Seed one run directly in the database for the dev user's org (`c.get("/me")` creates it; find it with `SELECT org_id FROM members WHERE user_id = :u` using `os.environ["DEV_USER_ID"]`). Helper `_seed_run(c) -> dict` creates, via `admin_tx`: a project, a document set, a test set, 3 test cases (positions 1–3, q3 with `evidence NULL` and its results' contexts all `relevant: null`), two setups named "A: small" and "B: hybrid", a run whose `snapshot` is `{"setups": {<a>: {"name": "A: small"}, <b>: {"name": "B: hybrid"}}}`, and run results: q1 only A passes, q2 only B passes, q3 both pass. Then rename setup A in the `setups` table to "renamed". Returns ids.

```python
def test_summary_without_group():
    c = TestClient(app); s = _seed_run(c)
    r = c.get(f"/runs/{s['run']}/compare", params={"a": s["a"], "b": s["b"]})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["counts"] == {"only_a": 1, "only_b": 1, "both_fail": 0, "both_pass": 1}
    assert body["summary"]["a"]["name"] == "A: small"          # snapshot name, not "renamed"
    assert body["summary"]["a"]["cost_inr_per_q"] is not None
    assert body["items"] == [] and body["group"] is None

def test_group_items_and_paging():
    c = TestClient(app); s = _seed_run(c)
    q = {"a": s["a"], "b": s["b"], "group": "both_pass"}
    body = c.get(f"/runs/{s['run']}/compare", params=q).json()
    assert body["total"] == 1 and body["items"][0]["a"]["evidence_rank"] is None
    past = c.get(f"/runs/{s['run']}/compare", params={**q, "offset": 5}).json()
    assert past["total"] == 1 and past["items"] == []

def test_same_setup_twice_is_422():
    c = TestClient(app); s = _seed_run(c)
    r = c.get(f"/runs/{s['run']}/compare", params={"a": s["a"], "b": s["a"]})
    assert r.status_code == 422 and r.json()["detail"] == "Pick two different setups."

def test_setup_not_in_run_is_422():
    c = TestClient(app); s = _seed_run(c)
    r = c.get(f"/runs/{s['run']}/compare", params={"a": s["a"], "b": str(uuid.uuid4())})
    assert r.status_code == 422

def test_other_orgs_run_is_404():
    c = TestClient(app); other = _seed_run_in_new_org()   # same seed, org named "pytest-cmp-…"
    r = c.get(f"/runs/{other['run']}/compare", params={"a": other["a"], "b": other["b"]})
    assert r.status_code == 404
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && uv run pytest tests/test_compare_api.py -v`
Expected: FAIL, the route returns 404 for every call

- [ ] **Step 3: Add the schemas to `backend/app/schemas.py`, then `compare_runs(run_id: str, a: UUID, b: UUID, group: Literal[...] | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0), p: Principal = Depends(get_principal)) -> CompareOut` in `backend/app/api/runs.py`**

Load results with the same SELECT as `read_results` (no setup filter), cast `cost_usd` to float, call `compare_setups`, slice the chosen group with `offset`/`limit`. Add the row to `docs/api.md`.

- [ ] **Step 4: Run the whole backend suite**

Run: `cd backend && uv run pytest -q`
Expected: all pass, including the 5 new tests

- [ ] **Step 5: Commit**

```bash
git add backend/app/schemas.py backend/app/api/runs.py backend/tests/test_compare_api.py docs/api.md
git commit -m "Add GET /runs/{run_id}/compare for two setups of one run"
```

---

### Task 3: Compare section on the scoreboard

**Files:**
- Modify: `web/src/api/schema.d.ts` (regenerated, not hand-edited)
- Modify: `web/src/api/client.ts` (type aliases)
- Modify: `web/src/api/hooks.ts` (new hook after `useResults`)
- Modify: `web/src/lib/glossary.ts` (two entries)
- Create: `web/src/components/CompareSetups.tsx`
- Modify: `web/src/pages/Scoreboard.tsx` (render the section below the board)
- Modify: `docs/web-app.md` (the new section and hook)

**Interfaces:**
- Consumes: the route and schemas from Task 2.
- Produces:
  - Types in `client.ts`: `CompareOut = Schemas['CompareOut']`, `CompareItem = Schemas['CompareItem']`, `CompareGroup = NonNullable<CompareOut['group']>`
  - `useCompare(runId: string, query: { a: string; b: string; group?: CompareGroup; limit?: number; offset?: number }, enabled = true)`: query key `['compare', runId, query]`, calls `api.GET('/runs/{run_id}/compare', …)` like `useResults`.
  - Glossary keys `pass_mark` ("Pass mark": a question passes when its quality is 0.5 or higher and it had no error) and `evidence_rank` ("Evidence rank": where the passage containing the evidence quote came in the setup's search results; "not found" means it wasn't in the top k).
  - `export function CompareSetups({ runId, setups, recommendedId }: { runId: string; setups: { setup_id: string; name: string; rank: number }[]; recommendedId: string | null })`, rendered inside `<section id="compare">`.
  - URL contract: `?a=<setup_id>&b=<setup_id>&q=<test_case_id>` via `useSearchParams`. Task 4 writes these links.

- [ ] **Step 1: Regenerate the API types**

Run: `cd web && npm run gen:api && grep -c "CompareOut" src/api/schema.d.ts`
Expected: a count of at least 1

- [ ] **Step 2: Add the aliases, `useCompare` and the two glossary entries**

- [ ] **Step 3: Build `CompareSetups` in `web/src/components/CompareSetups.tsx`**

Behaviour the spec fixes:
- Two `Select`s (A, B) and a swap button. Defaults: B = `recommendedId`, A = the best-ranked other setup. Ids from the URL win only when both are setups in `setups` and differ; otherwise use the defaults. Selection changes update the URL (`replace: true`).
- Summary line from `summary` (one `useCompare` call without `group`): `"{B} fixes {only_b} · breaks {only_a} · both fail {both_fail} · both pass {both_pass}"`, then the p95 latency difference and the per-question cost difference (B − A, signed, via `ms()` and `inr()` on `cost_inr_per_q`).
- Four collapsible groups, in the order `only_b`, `only_a`, `both_fail`, `both_pass`, titled "Only {B} passed", "Only {A} passed", "Both failed", "Both passed", each with its count. The first two start open. A group fetches its items only when open, 50 at a time, with "Show more" while `items.length < total`.
- A question row shows the question, then A | B columns with the evidence rank ("evidence at #N", "evidence not in top {k}", or "no evidence quote" when the question's `evidence` is null), quality to 2 decimals, and latency. Expanding shows the reference answer, both answers, and both context lists with relevant passages highlighted.
- When `q` is in the URL, its row starts expanded and scrolls into view once its group has loaded. If it's in a closed group, open that group.
- `Explain` next to "Pass mark" and "Evidence rank".

- [ ] **Step 4: Render it in `Scoreboard.tsx`** below the board, only when the run is final and has at least two setups with results (use `summary.setups`).

- [ ] **Step 5: Type-check and build**

Run: `cd web && npm run build`
Expected: exits 0 with no TypeScript errors

- [ ] **Step 6: Check it in the browser against the local stack**

Run the backend and web locally (`docs/setup.md`), open a finished run's scoreboard and check:
- the defaults are runner-up vs recommended
- the counts add up to `compared`
- opening "Both passed" makes one new request
- `?a=<bad id>` falls back to the defaults
- `?q=` expands and scrolls to the question

Expected: all five hold.

- [ ] **Step 7: Commit**

```bash
git add web/src docs/web-app.md
git commit -m "Add a Compare two setups section to the scoreboard"
```

---

### Task 4: Link insight examples into the comparison

**Files:**
- Modify: `web/src/pages/Scoreboard.tsx` (`InsightRow`, `Examples`)

**Interfaces:**
- Consumes: the URL contract from Task 3 and `Insight.vs_setup_id`, `summary.recommended_setup_id`.
- Produces: each example item links to `?a={vs_setup_id}&b={recommended_setup_id}&q={test_case_id}#compare` (in-page `Link`, keeping the current path).

- [ ] **Step 1: Pass `vsSetupId` and `recommendedId` down to `Examples` and wrap each item in the link**

- [ ] **Step 2: Build**

Run: `cd web && npm run build`
Expected: exits 0

- [ ] **Step 3: Check in the browser**

Click an example under an insight. Expected: the comparison shows that pair, the question is expanded and in view.

- [ ] **Step 4: Commit**

```bash
git add web/src/pages/Scoreboard.tsx
git commit -m "Link scoreboard insight examples to the setup comparison"
```
