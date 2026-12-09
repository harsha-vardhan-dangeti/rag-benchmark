"""Document sources other than upload. A public GitHub folder is fetched by the ingest worker."""

from __future__ import annotations

import httpx

from app.db import execute, tenant_tx
from app.jobqueue import set_job
from app.rag.parsing import SUPPORTED_EXTENSIONS
from app.workers.ingest import ingest_document_set


def list_github_files(repo: str, path: str, ref: str, max_files: int) -> list[str]:
    r = httpx.get(f"https://api.github.com/repos/{repo}/git/trees/{ref}?recursive=1",
                  headers={"Accept": "application/vnd.github+json"}, timeout=60)
    r.raise_for_status()
    prefix = path.strip("/") + "/" if path.strip("/") else ""
    files = [t["path"] for t in r.json().get("tree", [])
             if t["type"] == "blob" and t["path"].startswith(prefix)
             and any(t["path"].lower().endswith(e) for e in SUPPORTED_EXTENSIONS)]
    return sorted(files)[:max_files]


def fetch_github_source(org_id: str, document_set_id: str, repo: str, path: str, ref: str, max_files: int,
                        job_id: str | None = None) -> None:
    from app.api.documents import store_files

    set_job(org_id, job_id, "running")
    try:
        paths = list_github_files(repo, path, ref, max_files)
        if not paths:
            raise RuntimeError(f"No supported files under {repo}/{path}@{ref}")
        payload = []
        with httpx.Client(timeout=60) as client:
            for fp in paths:
                resp = client.get(f"https://raw.githubusercontent.com/{repo}/{ref}/{fp}")
                resp.raise_for_status()
                payload.append((fp, resp.content, f"https://github.com/{repo}/blob/{ref}/{fp}"))
        with tenant_tx(org_id) as conn:
            store_files(conn, org_id, document_set_id, payload)
    except Exception as e:
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE document_sets SET status = 'failed', error = :e WHERE document_set_id = :d",
                    {"e": f"{type(e).__name__}: {e}"[:1000], "d": document_set_id})
        set_job(org_id, job_id, "failed", str(e)[:1000])
        raise
    ingest_document_set(org_id, document_set_id, job_id)
