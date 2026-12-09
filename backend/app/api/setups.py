from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.common import get_owned, get_project
from app.auth import Principal, get_principal
from app.db import execute, one, rows, tenant_tx
from app.jobqueue import INGEST, create_job, enqueue
from app.keys import llm_for_org
from app.presets import preset_setups
from app.schemas import SetupIn, SetupOut
from app.workers.ingest import index_project

router = APIRouter(tags=["setups"])


def _ready(conn, project_id: str, cfg: dict) -> bool:
    """Is there a ready index of this chunk config + embedding model for every document set?"""
    r = one(conn, """
        SELECT count(*) FILTER (WHERE i.status = 'ready') AS ready, count(ds.document_set_id) AS total
        FROM document_sets ds
        LEFT JOIN chunk_configs cc ON cc.project_id = ds.project_id AND cc.chunk_size = :s AND cc.overlap = :o
        LEFT JOIN indexes i ON i.document_set_id = ds.document_set_id AND i.chunk_config_id = cc.chunk_config_id
                           AND i.embedding_model = :m
        WHERE ds.project_id = :p""", {"p": project_id, "s": cfg["chunk_size"], "o": cfg.get("overlap", 0),
                                       "m": cfg["embedding_model"]})
    return bool(r["total"]) and r["ready"] == r["total"]


def _out(conn, row) -> SetupOut:
    return SetupOut(**{k: row[k] for k in ("setup_id", "project_id", "name", "config", "archived", "created_at")},
                    index_ready=_ready(conn, str(row["project_id"]), row["config"]))


@router.get("/projects/{project_id}/setups", response_model=list[SetupOut])
def list_setups(project_id: str, include_archived: bool = False, p: Principal = Depends(get_principal)) -> list[SetupOut]:
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        sql = "SELECT * FROM setups WHERE project_id = :p" + ("" if include_archived else " AND NOT archived") + " ORDER BY name"
        return [_out(conn, r) for r in rows(conn, sql, {"p": project_id})]


@router.post("/projects/{project_id}/setups", response_model=SetupOut, status_code=status.HTTP_201_CREATED)
def create_setup(project_id: str, body: SetupIn, p: Principal = Depends(get_principal)) -> SetupOut:
    """Save a retrieval + answer recipe. Missing indexes for its chunk size are built in the background."""
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        row = one(conn, "INSERT INTO setups (org_id, project_id, name, config) VALUES (:o, :p, :n, CAST(:c AS jsonb)) RETURNING *",
                  {"o": p.org_id, "p": project_id, "n": body.name, "c": body.config.model_dump()})
        need_index = not _ready(conn, project_id, row["config"])
        has_docs = one(conn, "SELECT count(*) AS n FROM document_sets WHERE project_id = :p", {"p": project_id})["n"] > 0
        job_id = create_job(conn, p.org_id, "index", project_id) if (need_index and has_docs) else None
        out = _out(conn, row)
    if job_id:
        enqueue(INGEST, index_project, p.org_id, project_id, job_id)
    return out


@router.post("/projects/{project_id}/setups/presets", response_model=list[SetupOut], status_code=status.HTTP_201_CREATED)
def add_presets(project_id: str, p: Principal = Depends(get_principal)) -> list[SetupOut]:
    """Add the four standard designs (small chunks, big chunks, hybrid, hybrid + rerank) with current default models."""
    llm = llm_for_org(p.org_id)
    out = []
    for s in preset_setups(llm.default_embedding_model(), llm.default_answer_model()):
        from app.schemas import SetupConfig

        out.append(create_setup(project_id, SetupIn(name=s["name"], config=SetupConfig(**s["config"])), p))
    return out


@router.delete("/setups/{setup_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_setup(setup_id: str, p: Principal = Depends(get_principal)) -> None:
    """Setups are archived, not deleted, so past runs stay explainable."""
    with tenant_tx(p.org_id) as conn:
        get_owned(conn, p, "setups", "setup_id", setup_id, "Setup")
        execute(conn, "UPDATE setups SET archived = true WHERE setup_id = :s", {"s": setup_id})
