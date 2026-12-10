from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.common import get_project
from app.auth import Principal, get_principal, require_user
from app.config import get_settings
from app.db import admin_tx, execute, one, rows, tenant_tx
from app.keys import llm_for_org
from app.presets import preset_setups
from app.schemas import GateConfig, HistoryPoint, Me, ProjectIn, ProjectOut, ProjectPatch, ProjectVerdict, VerdictSetup

router = APIRouter(tags=["projects"])


@router.get("/me", response_model=Me)
def me(p: Principal = Depends(get_principal)) -> Me:
    with admin_tx() as conn:
        org = one(conn, "SELECT name FROM orgs WHERE org_id = :o", {"o": p.org_id})
    llm = llm_for_org(p.org_id)
    return Me(user_id=p.user_id, email=p.email, org_id=p.org_id, org_name=org["name"], role=p.role,
              auth_mode=get_settings().auth_mode, offline_mode=not llm.has_openai,
              default_embedding_model=llm.default_embedding_model(), default_answer_model=llm.default_answer_model(),
              default_judge_model=llm.default_judge_model())


def _project_out(conn, row) -> ProjectOut:
    stats = one(conn, """
        SELECT (SELECT count(*) FROM document_sets WHERE project_id = :p) AS ds,
               (SELECT count(*) FROM test_sets WHERE project_id = :p) AS ts,
               (SELECT count(*) FROM runs WHERE project_id = :p) AS runs""", {"p": row["project_id"]})
    last = one(conn, "SELECT run_id, status, created_at, trigger FROM runs WHERE project_id = :p "
                     "ORDER BY created_at DESC LIMIT 1", {"p": row["project_id"]})
    # Prefer a full comparison over a short pull-request check: it answers more questions.
    done = one(conn, "SELECT run_id, created_at, summary FROM runs WHERE project_id = :p AND status = 'completed' "
                     "AND summary IS NOT NULL ORDER BY (trigger = 'ci'), created_at DESC LIMIT 1", {"p": row["project_id"]})
    return ProjectOut(**{k: row[k] for k in ("project_id", "name", "description", "created_at")},
                      gate_config=GateConfig(**row["gate_config"]), n_document_sets=stats["ds"],
                      n_test_sets=stats["ts"], n_runs=stats["runs"],
                      last_run={k: str(v) for k, v in last.items()} if last else None,
                      verdict=_verdict(done) if done else None)


def _verdict(run) -> ProjectVerdict | None:
    summary = run["summary"] or {}
    setups = summary.get("setups") or []
    if not setups:
        return None
    rec = summary.get("recommended_setup_id")
    return ProjectVerdict(
        run_id=run["run_id"], created_at=run["created_at"], n_questions=summary.get("n_questions"),
        setups=[VerdictSetup(name=s.get("name", "?"), quality=s.get("quality"), recommended=s.get("setup_id") == rec)
                for s in sorted(setups, key=lambda s: s.get("rank") or 99)])


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(p: Principal = Depends(get_principal)) -> list[ProjectOut]:
    with tenant_tx(p.org_id) as conn:
        sql = "SELECT * FROM projects" + (" WHERE project_id = :p" if p.project_id else "") + " ORDER BY created_at DESC"
        return [_project_out(conn, r) for r in rows(conn, sql, {"p": p.project_id})]


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectIn, p: Principal = Depends(require_user)) -> ProjectOut:
    llm = llm_for_org(p.org_id)
    with tenant_tx(p.org_id) as conn:
        row = one(conn, "INSERT INTO projects (org_id, name, description) VALUES (:o, :n, :d) RETURNING *",
                  {"o": p.org_id, "n": body.name, "d": body.description})
        # Start every project with the four retrieval designs from the brief.
        for s in preset_setups(llm.default_embedding_model(), llm.default_answer_model()):
            execute(conn, "INSERT INTO setups (org_id, project_id, name, config) VALUES (:o, :p, :n, CAST(:c AS jsonb))",
                    {"o": p.org_id, "p": row["project_id"], "n": s["name"], "c": s["config"]})
        return _project_out(conn, row)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def read_project(project_id: str, p: Principal = Depends(get_principal)) -> ProjectOut:
    with tenant_tx(p.org_id) as conn:
        return _project_out(conn, get_project(conn, p, project_id))


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, body: ProjectPatch, p: Principal = Depends(require_user)) -> ProjectOut:
    with tenant_tx(p.org_id) as conn:
        row = get_project(conn, p, project_id)
        row = one(conn, """UPDATE projects SET name = :n, description = :d, gate_config = CAST(:g AS jsonb)
                           WHERE project_id = :p RETURNING *""",
                  {"n": body.name or row["name"],
                   "d": body.description if body.description is not None else row["description"],
                   "g": (body.gate_config.model_dump() if body.gate_config else row["gate_config"]), "p": project_id})
        return _project_out(conn, row)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, p: Principal = Depends(require_user)) -> None:
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        # run_results/runs reference setups and test sets without cascade; remove runs first.
        execute(conn, "DELETE FROM runs WHERE project_id = :p", {"p": project_id})
        execute(conn, "DELETE FROM projects WHERE project_id = :p", {"p": project_id})


@router.get("/projects/{project_id}/history", response_model=list[HistoryPoint])
def run_history(project_id: str, limit: int = 30, p: Principal = Depends(get_principal)) -> list[HistoryPoint]:
    """Quality per setup across finished runs: the run-history line chart."""
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        runs = rows(conn, """SELECT run_id, created_at, trigger, git_sha, summary FROM runs
                             WHERE project_id = :p AND summary IS NOT NULL ORDER BY created_at DESC LIMIT :l""",
                    {"p": project_id, "l": limit})
    out = []
    for r in reversed(runs):
        for s in r["summary"].get("setups", []):
            out.append(HistoryPoint(run_id=r["run_id"], created_at=r["created_at"], trigger=r["trigger"],
                                    git_sha=r["git_sha"], setup_id=s["setup_id"], setup_name=s["name"],
                                    quality=s["quality"], metrics={k: v["mean"] for k, v in s["metrics"].items()}))
    return out
