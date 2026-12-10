"""The Kubernetes example project: one click in the web app (POST /demo) or `make demo` on the command line.

It creates the project, stores the 189 Kubernetes concept pages, queues indexing, and imports the drafted
exam as questions waiting for review. Nothing is approved on anyone's behalf.
"""

from __future__ import annotations

import json

from app.auth import Principal
from app.config import REPO_ROOT
from app.db import one, tenant_tx
from app.jobqueue import INGEST, create_job, enqueue

DOCS = REPO_ROOT / "data" / "k8s-docs"
TESTSET = REPO_ROOT / "data" / "k8s_testset.json"
PROJECT = "Kubernetes docs (demo)"
DESCRIPTION = ("Sample data: the Kubernetes concepts docs (CC BY 4.0). A public test track; nothing about the "
               "method depends on it.")
DOC_SET = "Kubernetes concepts"


def available() -> bool:
    return DOCS.is_dir() and TESTSET.is_file()


def k8s_url(rel: str) -> str:
    path = rel.removeprefix("concepts/").removesuffix(".md").removesuffix("_index").rstrip("/")
    return f"https://kubernetes.io/docs/concepts/{path}/".replace("//", "/").replace("https:/", "https://")


def find_project(p: Principal) -> str | None:
    with tenant_tx(p.org_id) as conn:
        row = one(conn, "SELECT project_id FROM projects WHERE name = :n", {"n": PROJECT})
    return str(row["project_id"]) if row else None


def load_demo(p: Principal) -> tuple[str, bool]:
    """Create (or reuse) the example project. Returns (project_id, created)."""
    from app.api.documents import store_files
    from app.api.projects import create_project
    from app.api.test_sets import import_test_set
    from app.schemas import ProjectIn, TestSetImport
    from app.workers.ingest import ingest_document_set

    project_id = find_project(p)
    created = project_id is None
    if created:
        project_id = str(create_project(ProjectIn(name=PROJECT, description=DESCRIPTION), p).project_id)

    files = sorted(DOCS.rglob("*.md"))
    payload = [(str(f.relative_to(DOCS)), f.read_bytes(), k8s_url(str(f.relative_to(DOCS)))) for f in files]
    with tenant_tx(p.org_id) as conn:
        ds = one(conn, "SELECT document_set_id FROM document_sets WHERE project_id = :p AND name = :n",
                 {"p": project_id, "n": DOC_SET})
        if not ds:
            ds = one(conn, "INSERT INTO document_sets (org_id, project_id, name, source_type, source_uri) "
                           "VALUES (:o, :p, :n, 'local', 'github:kubernetes/website/content/en/docs/concepts') "
                           "RETURNING document_set_id", {"o": p.org_id, "p": project_id, "n": DOC_SET})
        ds_id = str(ds["document_set_id"])
        stats = store_files(conn, p.org_id, ds_id, payload)
        job_id = create_job(conn, p.org_id, "ingest", ds_id) if (stats["added"] or stats["changed"]) else None
    if job_id:
        enqueue(INGEST, ingest_document_set, p.org_id, ds_id, job_id)

    data = json.loads(TESTSET.read_text())
    with tenant_tx(p.org_id) as conn:
        ts = one(conn, "SELECT test_set_id FROM test_sets WHERE project_id = :p AND name = :n LIMIT 1",
                 {"p": project_id, "n": data["name"]})
    if not ts:
        import_test_set(project_id, TestSetImport(document_set_id=ds_id, name=data["name"], drafted_by=data.get("drafted_by"), cases=[
            {"question": c["question"], "reference_answer": c["reference_answer"], "evidence": c["evidence"],
             "source_filename": c["source_filename"], "in_ci_subset": bool(c.get("ci"))} for c in data["cases"]]), p)
    return project_id, created
