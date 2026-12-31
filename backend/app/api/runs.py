"""Run the exam, read the scoreboard, and apply the CI gate."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.common import get_owned, get_project
from app.api.setups import _ready
from app.auth import Principal, get_principal
from app.config import get_settings
from app.db import execute, one, rows, tenant_tx
from app.evaluation.compare import compare_setups
from app.evaluation.gate import evaluate_gate
from app.evaluation.report import question_quality, quality_basis
from app.jobqueue import EVAL, create_job, enqueue
from app.keys import llm_for_org
from app.limits import monthly_usage
from app.schemas import (
    BaselineIn,
    BaselineOut,
    CompareGroup,
    CompareItem,
    CompareOut,
    CompareSetupStats,
    CompareSummary,
    GateConfig,
    GateOut,
    ResultsPage,
    RunIn,
    RunOut,
    RunResultOut,
)
from app.workers.evaluate import select_cases, start_run

router = APIRouter(tags=["runs"])


def _run_out(conn, row) -> RunOut:
    ts = one(conn, "SELECT version, name FROM test_sets WHERE test_set_id = :t", {"t": row["test_set_id"]})
    base = one(conn, "SELECT 1 AS x FROM baselines WHERE run_id = :r LIMIT 1", {"r": row["run_id"]})
    job = one(conn, "SELECT job_id FROM jobs WHERE kind = 'run' AND ref_id = :r ORDER BY created_at LIMIT 1",
              {"r": row["run_id"]})
    fields = {k: row[k] for k in RunOut.model_fields if k in row}
    fields["cost_usd"] = float(row["cost_usd"])
    return RunOut(**fields, test_set_version=ts["version"] if ts else None, test_set_name=ts["name"] if ts else None,
                  is_baseline=bool(base), job_id=job["job_id"] if job else None)


@router.post("/runs", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
def create_run(body: RunIn, p: Principal = Depends(get_principal)) -> RunOut:
    """Start a run: one frozen test set version x the chosen setups, under a token budget."""
    llm = llm_for_org(p.org_id)
    project_id = str(body.project_id)
    with tenant_tx(p.org_id) as conn:
        project = get_project(conn, p, project_id)
        month = monthly_usage(conn, p.org_id)
        if month.exhausted:
            raise HTTPException(status.HTTP_409_CONFLICT, month.message())
        if body.test_set_id:
            ts = get_owned(conn, p, "test_sets", "test_set_id", str(body.test_set_id), "Test set")
        else:
            ts = one(conn, "SELECT * FROM test_sets WHERE project_id = :p AND status = 'frozen' "
                           "ORDER BY frozen_at DESC LIMIT 1", {"p": project_id})
            if not ts:
                raise HTTPException(status.HTTP_409_CONFLICT, "No frozen test set: review and freeze one first.")
        if ts["status"] != "frozen":
            raise HTTPException(status.HTTP_409_CONFLICT, "Runs use frozen test sets only, so scores stay comparable.")
        if body.setup_ids:
            setups = rows(conn, "SELECT * FROM setups WHERE setup_id = ANY(CAST(:ids AS uuid[])) AND project_id = :p",
                          {"ids": [str(s) for s in body.setup_ids], "p": project_id})
            if len(setups) != len(set(body.setup_ids)):
                raise HTTPException(404, "One or more setups were not found in this project.")
        else:
            setups = rows(conn, "SELECT * FROM setups WHERE project_id = :p AND NOT archived ORDER BY name", {"p": project_id})
        if not setups:
            raise HTTPException(status.HTTP_409_CONFLICT, "No setups to run.")
        not_ready = [s["name"] for s in setups if not _ready(conn, project_id, s["config"])]
        if not_ready:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Indexes are still building for: {', '.join(not_ready)}.")
        for s in setups:
            if s["config"]["answer_model"].startswith("openai:") and not llm.has_openai:
                raise HTTPException(status.HTTP_409_CONFLICT, f"{s['name']} uses an OpenAI model but no key is configured.")
        org_settings = one(conn, "SELECT settings FROM orgs WHERE org_id = :o", {"o": p.org_id})["settings"] or {}
        budget = body.token_budget or int(org_settings.get("default_token_budget") or 2_000_000)
        subset = body.subset or (int(project["gate_config"].get("ci_subset", 20)) if body.trigger == "ci" else None)
        n_cases = len(select_cases(conn, str(ts["test_set_id"]), subset))
        snapshot = {
            "test_set": {"test_set_id": str(ts["test_set_id"]), "name": ts["name"], "version": ts["version"],
                         "n_questions": n_cases},
            "setups": {str(s["setup_id"]): {"name": s["name"], "config": s["config"]} for s in setups},
            "judge_model": org_settings.get("judge_model") or llm.default_judge_model(),
            "gate_config": project["gate_config"],
        }
        row = one(conn, """
            INSERT INTO runs (org_id, project_id, test_set_id, setup_ids, trigger, git_sha, git_ref, subset, token_budget, snapshot)
            VALUES (:o, :p, :t, CAST(:s AS uuid[]), :tr, :sha, :ref, :sub, :b, CAST(:snap AS jsonb)) RETURNING *""",
                  {"o": p.org_id, "p": project_id, "t": ts["test_set_id"], "s": [str(s["setup_id"]) for s in setups],
                   "tr": body.trigger, "sha": body.git_sha, "ref": body.git_ref, "sub": subset, "b": budget, "snap": snapshot})
        create_job(conn, p.org_id, "run", str(row["run_id"]))
        out = _run_out(conn, row)
    enqueue(EVAL, start_run, p.org_id, str(row["run_id"]), retries=0)
    return out


@router.get("/projects/{project_id}/runs", response_model=list[RunOut])
def list_runs(project_id: str, limit: int = 50, p: Principal = Depends(get_principal)) -> list[RunOut]:
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        return [_run_out(conn, r) for r in rows(conn, "SELECT * FROM runs WHERE project_id = :p ORDER BY created_at DESC LIMIT :l",
                                                {"p": project_id, "l": limit})]


@router.get("/runs/{run_id}", response_model=RunOut)
def read_run(run_id: str, p: Principal = Depends(get_principal)) -> RunOut:
    """Run status and the per-setup scoreboard once it finishes. Poll until status is final."""
    with tenant_tx(p.org_id) as conn:
        return _run_out(conn, get_owned(conn, p, "runs", "run_id", run_id, "Run"))


@router.get("/runs/{run_id}/results", response_model=ResultsPage)
def read_results(
    run_id: str,
    setup_id: str | None = None,
    test_case_id: str | None = None,
    sort: Literal["position", "worst", "best", "slowest"] = "position",
    failed_only: bool = False,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(get_principal),
) -> ResultsPage:
    """Per-question answers, retrieved contexts and scores (paged)."""
    with tenant_tx(p.org_id) as conn:
        get_owned(conn, p, "runs", "run_id", run_id, "Run")
        res = rows(conn, """
            SELECT rr.*, tc.question, tc.reference_answer, tc.evidence, tc.position FROM run_results rr
            JOIN test_cases tc ON tc.test_case_id = rr.test_case_id
            WHERE rr.run_id = :r AND (CAST(:s AS uuid) IS NULL OR rr.setup_id = CAST(:s AS uuid))
              AND (CAST(:t AS uuid) IS NULL OR rr.test_case_id = CAST(:t AS uuid))""",
                   {"r": run_id, "s": setup_id, "t": test_case_id})
    basis = quality_basis(res)
    for r in res:
        r["quality"] = question_quality(r["scores"], basis)
        r["cost_usd"] = float(r["cost_usd"])
    if failed_only:
        res = [r for r in res if r["error"] or (r["quality"] is not None and r["quality"] < 0.5)]
    keyed = {
        "position": lambda r: (r["position"], str(r["setup_id"])),
        "worst": lambda r: (r["quality"] if r["quality"] is not None else -1, r["position"]),
        "best": lambda r: (-(r["quality"] or 0), r["position"]),
        "slowest": lambda r: (-(r["latency_ms"] or 0),),
    }
    res.sort(key=keyed[sort])
    page = res[offset : offset + limit]
    return ResultsPage(total=len(res), items=[RunResultOut(**{k: r[k] for k in RunResultOut.model_fields}) for r in page])


@router.get("/runs/{run_id}/compare", response_model=CompareOut)
def compare_runs(
    run_id: str,
    a: UUID,
    b: UUID,
    group: CompareGroup | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(get_principal),
) -> CompareOut:
    """Two setups of one run, question by question: counts per pass/fail group, and one group's questions (paged)."""
    with tenant_tx(p.org_id) as conn:
        run = get_owned(conn, p, "runs", "run_id", run_id, "Run")
        res = rows(conn, """
            SELECT rr.*, tc.question, tc.reference_answer, tc.evidence, tc.position FROM run_results rr
            JOIN test_cases tc ON tc.test_case_id = rr.test_case_id
            WHERE rr.run_id = :r""", {"r": run_id})
    if a == b:
        raise HTTPException(422, "Pick two different setups.")
    answered = {str(r["setup_id"]) for r in res}
    if str(a) not in answered or str(b) not in answered:
        raise HTTPException(422, "That setup has no results in this run.")
    for r in res:
        r["cost_usd"] = float(r["cost_usd"])
    out = compare_setups(res, str(a), str(b))

    names = (run.get("snapshot") or {}).get("setups") or {}
    rate = get_settings().usd_to_inr

    def stats(sid: UUID, s: dict) -> CompareSetupStats:
        usd = s["cost_usd_per_q"]
        return CompareSetupStats(setup_id=sid, name=(names.get(str(sid)) or {}).get("name") or str(sid), **s,
                                 cost_inr_per_q=round(usd * rate, 4) if usd is not None else None)

    items = out["groups"][group] if group else []
    return CompareOut(
        summary=CompareSummary(compared=out["compared"], counts=out["counts"], a=stats(a, out["a"]), b=stats(b, out["b"])),
        group=group,
        total=len(items),
        items=[CompareItem(**i) for i in items[offset : offset + limit]],
    )


@router.post("/runs/{run_id}/gate", response_model=GateOut)
def gate(run_id: str, p: Principal = Depends(get_principal)) -> GateOut:
    """Compare a finished run with the metric floors and the project's baseline."""
    with tenant_tx(p.org_id) as conn:
        run = get_owned(conn, p, "runs", "run_id", run_id, "Run")
        if run["status"] not in ("completed", "budget_exceeded"):
            raise HTTPException(status.HTTP_409_CONFLICT, f"Run is {run['status']}; the gate needs a finished run.")
        project = get_project(conn, p, str(run["project_id"]))
        results = rows(conn, "SELECT * FROM run_results WHERE run_id = :r", {"r": run_id})
        baselines: dict[str, list] = {}
        for b in rows(conn, "SELECT setup_id, run_id FROM baselines WHERE project_id = :p", {"p": run["project_id"]}):
            if str(b["run_id"]) == run_id:
                continue
            baselines[str(b["setup_id"])] = rows(conn, "SELECT * FROM run_results WHERE run_id = :r AND setup_id = :s",
                                                 {"r": b["run_id"], "s": b["setup_id"]})
        qs = {str(r["test_case_id"]): r["question"] for r in rows(conn,
              "SELECT test_case_id, question FROM test_cases WHERE test_set_id = :t", {"t": run["test_set_id"]})}
    names = {sid: v["name"] for sid, v in run["snapshot"]["setups"].items()}
    cfg = GateConfig(**project["gate_config"]).model_dump()
    out = evaluate_gate(run_results=results, setup_names=names, baselines=baselines, gate_config=cfg,
                        basis=quality_basis(results), questions=qs)
    if run["status"] == "budget_exceeded":
        out["passed"] = False
        out["reasons"].insert(0, "The run stopped at its token budget or the monthly token limit before answering every question.")
    return GateOut(run_id=run_id, summary=run["summary"], **out)


@router.post("/projects/{project_id}/baselines", response_model=list[BaselineOut])
def set_baseline(project_id: str, body: BaselineIn, p: Principal = Depends(get_principal)) -> list[BaselineOut]:
    """Move the baseline on purpose, after a reviewed improvement. The gate never moves it by itself."""
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        run = get_owned(conn, p, "runs", "run_id", str(body.run_id), "Run")
        if run["status"] != "completed":
            raise HTTPException(status.HTTP_409_CONFLICT, "Only a completed run can become the baseline.")
        sids = [str(s) for s in (body.setup_ids or run["setup_ids"])]
        for sid in sids:
            execute(conn, """INSERT INTO baselines (project_id, setup_id, org_id, run_id, set_by) VALUES (:p, :s, :o, :r, :u)
                             ON CONFLICT (project_id, setup_id) DO UPDATE SET run_id = :r, set_by = :u, set_at = now()""",
                    {"p": project_id, "s": sid, "o": p.org_id, "r": str(body.run_id), "u": p.email or p.user_id})
    return list_baselines(project_id, p)


@router.get("/projects/{project_id}/baselines", response_model=list[BaselineOut])
def list_baselines(project_id: str, p: Principal = Depends(get_principal)) -> list[BaselineOut]:
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        rs = rows(conn, """SELECT b.*, s.name AS setup_name FROM baselines b JOIN setups s ON s.setup_id = b.setup_id
                           WHERE b.project_id = :p ORDER BY s.name""", {"p": project_id})
        return [BaselineOut(**{k: r[k] for k in BaselineOut.model_fields}) for r in rs]


@router.get("/jobs/{job_id}")
def read_job(job_id: str, p: Principal = Depends(get_principal)) -> dict:
    with tenant_tx(p.org_id) as conn:
        j = one(conn, "SELECT * FROM jobs WHERE job_id = :j", {"j": job_id})
    if not j:
        raise HTTPException(404, "Job not found")
    return {k: (str(v) if v is not None and k.endswith("_id") else v) for k, v in j.items() if k != "org_id"}
