"""Ingest worker: parse raw files, chunk them per chunk config, embed, and write the index.

Steps 2-6 of the ingestion flow run here. Unchanged files are skipped by content hash, so a
re-upload only re-chunks and re-embeds what changed. A document set is ready for evaluation
only once every index it needs is written.
"""

from __future__ import annotations

import traceback

from sqlalchemy import text

from app.db import execute, one, rows, tenant_tx, vec_literal
from app.jobqueue import set_job
from app.keys import llm_for_org
from app.llm.adapter import UsageMeter
from app.rag.chunking import chunk_text
from app.rag.parsing import parse
from app.storage import get_storage


def needed_indexes(conn, project_id: str, default_embedding_model: str) -> list[tuple[str, int, int, str]]:
    """(chunk_config_id, size, overlap, embedding_model) pairs that this project's setups use."""
    setups = rows(conn, "SELECT config FROM setups WHERE project_id = :p AND NOT archived", {"p": project_id})
    pairs = {(int(s["config"]["chunk_size"]), int(s["config"].get("overlap", 0)),
              s["config"].get("embedding_model") or default_embedding_model) for s in setups}
    if not pairs:
        pairs = {(512, 64, default_embedding_model), (1024, 128, default_embedding_model)}
    out = []
    org = one(conn, "SELECT org_id FROM projects WHERE project_id = :p", {"p": project_id})["org_id"]
    for size, overlap, model in sorted(pairs):
        cc = one(conn, """
            INSERT INTO chunk_configs (org_id, project_id, chunk_size, overlap) VALUES (:o, :p, :s, :ov)
            ON CONFLICT (project_id, chunk_size, overlap) DO UPDATE SET chunk_size = EXCLUDED.chunk_size
            RETURNING chunk_config_id""", {"o": org, "p": project_id, "s": size, "ov": overlap})
        out.append((str(cc["chunk_config_id"]), size, overlap, model))
    return out


def parse_pending(org_id: str, document_set_id: str) -> int:
    storage = get_storage()
    with tenant_tx(org_id) as conn:
        pending = rows(conn, "SELECT document_id, filename, storage_path FROM documents "
                             "WHERE document_set_id = :d AND text IS NULL", {"d": document_set_id})
    for doc in pending:
        parsed = parse(doc["filename"], storage.get(doc["storage_path"]))
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE documents SET text = :t, title = :ti, n_chars = :n WHERE document_id = :id",
                    {"t": parsed.text, "ti": parsed.title, "n": len(parsed.text), "id": doc["document_id"]})
    return len(pending)


def build_index(org_id: str, document_set_id: str, chunk_config_id: str, size: int, overlap: int, model: str) -> None:
    llm = llm_for_org(org_id)
    meter = UsageMeter()
    with tenant_tx(org_id) as conn:
        execute(conn, """
            INSERT INTO indexes (document_set_id, chunk_config_id, embedding_model, org_id, status)
            VALUES (:d, :c, :m, :o, 'indexing')
            ON CONFLICT (document_set_id, chunk_config_id, embedding_model)
            DO UPDATE SET status = 'indexing', error = NULL, updated_at = now()""",
                {"d": document_set_id, "c": chunk_config_id, "m": model, "o": org_id})
        project_id = one(conn, "SELECT project_id FROM document_sets WHERE document_set_id = :d", {"d": document_set_id})["project_id"]
        todo = rows(conn, """
            SELECT d.document_id, d.title, d.text FROM documents d
            WHERE d.document_set_id = :d AND d.text IS NOT NULL AND NOT EXISTS (
              SELECT 1 FROM chunks c WHERE c.document_id = d.document_id
                AND c.chunk_config_id = :c AND c.embedding_model = :m)
            ORDER BY d.filename""", {"d": document_set_id, "c": chunk_config_id, "m": model})
    try:
        for doc in todo:
            chunks = chunk_text(doc["text"], size, overlap, title=doc["title"])
            if not chunks:
                continue
            vecs, usage = llm.embed(model, [c.text for c in chunks], kind="passage")
            meter.add("embed", usage)
            params = [{
                "o": org_id, "doc": doc["document_id"], "ds": document_set_id, "cc": chunk_config_id, "m": model,
                "ord": c.ord, "t": c.text, "n": c.n_tokens, "e": vec_literal(v),
            } for c, v in zip(chunks, vecs)]
            # One transaction per document, so a retry resumes where it stopped.
            with tenant_tx(org_id) as conn:
                conn.execute(text("""
                    INSERT INTO chunks (org_id, document_id, document_set_id, chunk_config_id, embedding_model,
                                        ord, text, n_tokens, embedding)
                    VALUES (:o, :doc, :ds, :cc, :m, :ord, :t, :n, CAST(:e AS vector))"""), params)
        with tenant_tx(org_id) as conn:
            stats = one(conn, "SELECT count(*) AS n, coalesce(sum(n_tokens), 0) AS t FROM chunks "
                              "WHERE document_set_id = :d AND chunk_config_id = :c AND embedding_model = :m",
                        {"d": document_set_id, "c": chunk_config_id, "m": model})
            execute(conn, "UPDATE indexes SET status = 'ready', n_chunks = :n, n_tokens = :t, updated_at = now() "
                          "WHERE document_set_id = :d AND chunk_config_id = :c AND embedding_model = :m",
                    {"n": stats["n"], "t": stats["t"], "d": document_set_id, "c": chunk_config_id, "m": model})
            record_usage(conn, org_id, str(project_id), None, meter)
    except Exception as e:
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE indexes SET status = 'failed', error = :e, updated_at = now() "
                          "WHERE document_set_id = :d AND chunk_config_id = :c AND embedding_model = :m",
                    {"e": str(e)[:1000], "d": document_set_id, "c": chunk_config_id, "m": model})
            record_usage(conn, org_id, str(project_id), None, meter)
        raise


def record_usage(conn, org_id: str, project_id: str | None, run_id: str | None, meter: UsageMeter) -> None:
    for (kind, model), u in meter.items.items():
        if u.tokens == 0:
            continue
        execute(conn, "INSERT INTO usage_events (org_id, project_id, run_id, kind, model, tokens, cost_usd) "
                      "VALUES (:o, :p, :r, :k, :m, :t, :c)",
                {"o": org_id, "p": project_id, "r": run_id, "k": kind, "m": model, "t": u.tokens, "c": u.cost_usd})


def ingest_document_set(org_id: str, document_set_id: str, job_id: str | None = None) -> None:
    """Parse new files, then build every index this project's setups need."""
    set_job(org_id, job_id, "running")
    try:
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE document_sets SET status = 'indexing', error = NULL WHERE document_set_id = :d",
                    {"d": document_set_id})
            ds = one(conn, "SELECT project_id FROM document_sets WHERE document_set_id = :d", {"d": document_set_id})
        parse_pending(org_id, document_set_id)
        default_model = llm_for_org(org_id).default_embedding_model()
        with tenant_tx(org_id) as conn:
            pairs = needed_indexes(conn, str(ds["project_id"]), default_model)
        for cc_id, size, overlap, model in pairs:
            build_index(org_id, document_set_id, cc_id, size, overlap, model)
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE document_sets SET status = 'ready' WHERE document_set_id = :d", {"d": document_set_id})
        set_job(org_id, job_id, "done")
    except Exception as e:
        traceback.print_exc()
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE document_sets SET status = 'failed', error = :e WHERE document_set_id = :d",
                    {"e": f"{type(e).__name__}: {e}"[:1000], "d": document_set_id})
        set_job(org_id, job_id, "failed", f"{type(e).__name__}: {e}"[:1000])
        raise


def index_project(org_id: str, project_id: str, job_id: str | None = None) -> None:
    """Build missing indexes for every document set in a project (after a new setup is saved)."""
    with tenant_tx(org_id) as conn:
        sets = rows(conn, "SELECT document_set_id FROM document_sets WHERE project_id = :p", {"p": project_id})
    for s in sets:
        ingest_document_set(org_id, str(s["document_set_id"]), None)
    set_job(org_id, job_id, "done")
