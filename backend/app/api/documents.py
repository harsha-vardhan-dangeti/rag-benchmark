from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.common import get_owned, get_project
from app.auth import Principal, get_principal
from app.db import execute, one, rows, tenant_tx
from app.jobqueue import INGEST, create_job, enqueue
from app.rag.parsing import SUPPORTED_EXTENSIONS
from app.schemas import Accepted, DocumentOut, DocumentSetDetail, DocumentSetOut, GithubSource, IndexOut
from app.sources import fetch_github_source
from app.storage import content_hash, get_storage, object_key
from app.workers.ingest import ingest_document_set

router = APIRouter(tags=["documents"])

MAX_FILE_BYTES = 25 * 1024 * 1024


def store_files(conn, org_id: str, document_set_id: str, files: list[tuple[str, bytes, str | None]]) -> dict[str, int]:
    """Store raw files. Unchanged files (same content hash) are skipped; changed ones are re-parsed
    and their old chunks dropped, so only what changed is re-chunked and re-embedded."""
    storage = get_storage()
    added = changed = unchanged = 0
    for filename, data, source_url in files:
        digest = content_hash(data)
        existing = one(conn, "SELECT document_id, content_hash FROM documents WHERE document_set_id = :d AND filename = :f",
                       {"d": document_set_id, "f": filename})
        if existing and existing["content_hash"] == digest:
            unchanged += 1
            continue
        key = storage.put(object_key(org_id, document_set_id, digest, filename), data)
        if existing:
            execute(conn, "DELETE FROM chunks WHERE document_id = :id", {"id": existing["document_id"]})
            execute(conn, """UPDATE documents SET storage_path = :k, content_hash = :h, text = NULL, n_chars = 0,
                             source_url = coalesce(:u, source_url) WHERE document_id = :id""",
                    {"k": key, "h": digest, "u": source_url, "id": existing["document_id"]})
            changed += 1
        else:
            execute(conn, """INSERT INTO documents (org_id, document_set_id, filename, storage_path, content_hash, source_url, mime_type)
                             VALUES (:o, :d, :f, :k, :h, :u, :m)""",
                    {"o": org_id, "d": document_set_id, "f": filename, "k": key, "h": digest, "u": source_url,
                     "m": filename.rsplit(".", 1)[-1].lower()})
            added += 1
    return {"added": added, "changed": changed, "unchanged": unchanged}


async def _read_uploads(files: list[UploadFile]) -> list[tuple[str, bytes, str | None]]:
    out = []
    for f in files:
        name = f.filename or "upload"
        if not any(name.lower().endswith(ext) for ext in SUPPORTED_EXTENSIONS):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"{name}: unsupported type. Upload {', '.join(sorted(SUPPORTED_EXTENSIONS))}.")
        data = await f.read()
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"{name} is larger than 25 MB.")
        out.append((name, data, None))
    return out


@router.post("/projects/{project_id}/document-sets", response_model=Accepted, status_code=status.HTTP_202_ACCEPTED)
async def upload_document_set(
    project_id: str,
    name: str = Form(...),
    files: list[UploadFile] = File(...),
    p: Principal = Depends(get_principal),
) -> Accepted:
    """Upload PDF, HTML, Markdown or text files as a new document set, and queue ingestion."""
    payload = await _read_uploads(files)
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        ds = one(conn, "INSERT INTO document_sets (org_id, project_id, name, source_type) VALUES (:o, :p, :n, 'upload') "
                       "RETURNING document_set_id", {"o": p.org_id, "p": project_id, "n": name})
        ds_id = str(ds["document_set_id"])
        store_files(conn, p.org_id, ds_id, payload)
        job_id = create_job(conn, p.org_id, "ingest", ds_id)
    enqueue(INGEST, ingest_document_set, p.org_id, ds_id, job_id)
    return Accepted(job_id=job_id, id=ds_id)


@router.post("/projects/{project_id}/document-sets/github", response_model=Accepted, status_code=status.HTTP_202_ACCEPTED)
def link_github_folder(project_id: str, body: GithubSource, p: Principal = Depends(get_principal)) -> Accepted:
    """Link a folder of a public GitHub repository. The worker fetches its Markdown/HTML files."""
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        uri = f"github:{body.repo}/{body.path.strip('/')}@{body.ref}"
        ds = one(conn, "INSERT INTO document_sets (org_id, project_id, name, source_type, source_uri) "
                       "VALUES (:o, :p, :n, 'github', :u) RETURNING document_set_id",
                 {"o": p.org_id, "p": project_id, "n": body.name, "u": uri})
        ds_id = str(ds["document_set_id"])
        job_id = create_job(conn, p.org_id, "ingest", ds_id)
    enqueue(INGEST, fetch_github_source, p.org_id, ds_id, body.repo, body.path, body.ref, body.max_files, job_id)
    return Accepted(job_id=job_id, id=ds_id)


@router.post("/document-sets/{document_set_id}/files", response_model=Accepted, status_code=status.HTTP_202_ACCEPTED)
async def add_files(document_set_id: str, files: list[UploadFile] = File(...), p: Principal = Depends(get_principal)) -> Accepted:
    """Add or replace files in a document set. Unchanged files are skipped by content hash."""
    payload = await _read_uploads(files)
    with tenant_tx(p.org_id) as conn:
        get_owned(conn, p, "document_sets", "document_set_id", document_set_id, "Document set")
        store_files(conn, p.org_id, document_set_id, payload)
        job_id = create_job(conn, p.org_id, "ingest", document_set_id)
    enqueue(INGEST, ingest_document_set, p.org_id, document_set_id, job_id)
    return Accepted(job_id=job_id, id=document_set_id)


def _ds_out(conn, row, detail: bool = False):
    n = one(conn, "SELECT count(*) AS n FROM documents WHERE document_set_id = :d", {"d": row["document_set_id"]})["n"]
    idx = rows(conn, """SELECT i.*, cc.chunk_size, cc.overlap FROM indexes i
                        JOIN chunk_configs cc ON cc.chunk_config_id = i.chunk_config_id
                        WHERE i.document_set_id = :d ORDER BY cc.chunk_size, i.embedding_model""",
               {"d": row["document_set_id"]})
    base = {k: row[k] for k in ("document_set_id", "project_id", "name", "source_type", "source_uri", "status", "error", "created_at")}
    indexes = [IndexOut(**{k: i[k] for k in IndexOut.model_fields}) for i in idx]
    if not detail:
        return DocumentSetOut(**base, n_documents=n, indexes=indexes)
    docs = rows(conn, """SELECT document_id, filename, title, source_url, n_chars, content_hash, text IS NOT NULL AS parsed
                         FROM documents WHERE document_set_id = :d ORDER BY filename""", {"d": row["document_set_id"]})
    return DocumentSetDetail(**base, n_documents=n, indexes=indexes, documents=[DocumentOut(**d) for d in docs])


@router.get("/projects/{project_id}/document-sets", response_model=list[DocumentSetOut])
def list_document_sets(project_id: str, p: Principal = Depends(get_principal)) -> list[DocumentSetOut]:
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        return [_ds_out(conn, r) for r in rows(conn, "SELECT * FROM document_sets WHERE project_id = :p ORDER BY created_at DESC",
                                               {"p": project_id})]


@router.get("/document-sets/{document_set_id}", response_model=DocumentSetDetail)
def read_document_set(document_set_id: str, p: Principal = Depends(get_principal)) -> DocumentSetDetail:
    """Indexing status per chunk config, and the documents in the set."""
    with tenant_tx(p.org_id) as conn:
        row = get_owned(conn, p, "document_sets", "document_set_id", document_set_id, "Document set")
        return _ds_out(conn, row, detail=True)


@router.post("/document-sets/{document_set_id}/reindex", response_model=Accepted, status_code=status.HTTP_202_ACCEPTED)
def reindex(document_set_id: str, p: Principal = Depends(get_principal)) -> Accepted:
    """Build any missing indexes (for example after adding a setup with a new chunk size)."""
    with tenant_tx(p.org_id) as conn:
        get_owned(conn, p, "document_sets", "document_set_id", document_set_id, "Document set")
        job_id = create_job(conn, p.org_id, "ingest", document_set_id)
    enqueue(INGEST, ingest_document_set, p.org_id, document_set_id, job_id)
    return Accepted(job_id=job_id, id=document_set_id)


@router.get("/documents/{document_id}")
def read_document(document_id: str, p: Principal = Depends(get_principal)) -> dict:
    with tenant_tx(p.org_id) as conn:
        row = one(conn, """SELECT d.document_id, d.filename, d.title, d.source_url, d.text, ds.project_id
                           FROM documents d JOIN document_sets ds ON ds.document_set_id = d.document_set_id
                           WHERE d.document_id = :d""", {"d": document_id})
        if not row:
            raise HTTPException(404, "Document not found")
        p.check_project(str(row["project_id"]))
        return {k: (str(v) if k.endswith("_id") else v) for k, v in row.items()}
