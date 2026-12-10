"""Build the exam: draft questions with an LLM (or import them), review each, then freeze a version."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.common import excerpt, get_owned, get_project
from app.auth import Principal, get_principal
from app.db import execute, one, rows, tenant_tx
from app.jobqueue import EVAL, create_job, enqueue
from app.limits import monthly_usage
from app.schemas import (
    Accepted, DraftRequest, TestCaseIn, TestCaseOut, TestCasePatch, TestSetDetail, TestSetImport, TestSetOut,
)
from app.workers.evaluate import draft_test_set

router = APIRouter(tags=["test sets"])


def _counts(conn, test_set_id) -> dict[str, int]:
    r = rows(conn, "SELECT review_status, count(*) AS n FROM test_cases WHERE test_set_id = :t GROUP BY 1", {"t": test_set_id})
    c = {x["review_status"]: x["n"] for x in r}
    return {"approved": c.get("approved", 0), "pending": c.get("pending", 0), "deleted": c.get("deleted", 0),
            "total": c.get("approved", 0) + c.get("pending", 0),
            "ci_subset": one(conn, "SELECT count(*) AS n FROM test_cases WHERE test_set_id = :t AND in_ci_subset "
                                   "AND review_status = 'approved'", {"t": test_set_id})["n"]}


def _ts_out(conn, row, cls=TestSetOut, **extra):
    fields = {k: row[k] for k in TestSetOut.model_fields if k in row}
    return cls(**fields, counts=_counts(conn, row["test_set_id"]), **extra)


def _cases(conn, test_set_id: str, include_deleted: bool = True) -> list[TestCaseOut]:
    cs = rows(conn, f"""
        SELECT tc.*, d.title AS source_title, d.source_url, d.text AS doc_text FROM test_cases tc
        LEFT JOIN documents d ON d.document_id = tc.source_document_id
        WHERE tc.test_set_id = :t {'' if include_deleted else "AND tc.review_status <> 'deleted'"}
        ORDER BY tc.position, tc.created_at""", {"t": test_set_id})
    out = []
    for c in cs:
        c["source_excerpt"] = excerpt(c.pop("doc_text"), c["evidence"])
        out.append(TestCaseOut(**{k: c[k] for k in TestCaseOut.model_fields if k in c}))
    return out


def _editable(row) -> None:
    if row["status"] == "frozen":
        raise HTTPException(status.HTTP_409_CONFLICT, "This test set version is frozen. Create a new version to edit it.")
    if row["status"] == "drafting":
        raise HTTPException(status.HTTP_409_CONFLICT, "Questions are still being drafted.")


@router.post("/projects/{project_id}/test-sets/draft", response_model=Accepted, status_code=status.HTTP_202_ACCEPTED)
def draft(project_id: str, body: DraftRequest, p: Principal = Depends(get_principal)) -> Accepted:
    """Queue LLM drafting of questions from a ready document set (at most two chunks per document)."""
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        ds = get_owned(conn, p, "document_sets", "document_set_id", str(body.document_set_id), "Document set")
        month = monthly_usage(conn, p.org_id)
        if month.exhausted:
            raise HTTPException(status.HTTP_409_CONFLICT, month.message())
        if ds["status"] != "ready":
            raise HTTPException(status.HTTP_409_CONFLICT, "The document set is not indexed yet.")
        ts = one(conn, """INSERT INTO test_sets (org_id, project_id, document_set_id, name, status)
                          VALUES (:o, :p, :d, :n, 'drafting') RETURNING test_set_id""",
                 {"o": p.org_id, "p": project_id, "d": str(body.document_set_id), "n": body.name})
        ts_id = str(ts["test_set_id"])
        job_id = create_job(conn, p.org_id, "draft", ts_id)
    enqueue(EVAL, draft_test_set, p.org_id, ts_id, body.n_questions, job_id, retries=0)
    return Accepted(job_id=job_id, id=ts_id)


@router.post("/projects/{project_id}/test-sets/import", response_model=TestSetOut, status_code=status.HTTP_201_CREATED)
def import_test_set(project_id: str, body: TestSetImport, p: Principal = Depends(get_principal)) -> TestSetOut:
    """Import questions (for example an LLM-drafted file). They arrive as drafts awaiting review."""
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        get_owned(conn, p, "document_sets", "document_set_id", str(body.document_set_id), "Document set")
        docs = {r["filename"]: r["document_id"] for r in rows(conn, "SELECT filename, document_id FROM documents "
                                                                    "WHERE document_set_id = :d", {"d": str(body.document_set_id)})}
        ts = one(conn, """INSERT INTO test_sets (org_id, project_id, document_set_id, name, status, drafted_by)
                          VALUES (:o, :p, :d, :n, 'draft', :b) RETURNING *""",
                 {"o": p.org_id, "p": project_id, "d": str(body.document_set_id), "n": body.name, "b": body.drafted_by})
        for i, c in enumerate(body.cases):
            execute(conn, """INSERT INTO test_cases (org_id, test_set_id, position, question, reference_answer, evidence,
                                                     source_document_id, origin, in_ci_subset)
                             VALUES (:o, :t, :i, :q, :a, :e, :d, 'import', :ci)""",
                    {"o": p.org_id, "t": ts["test_set_id"], "i": i, "q": c.question, "a": c.reference_answer,
                     "e": c.evidence, "d": docs.get(c.source_filename or ""), "ci": c.in_ci_subset})
        return _ts_out(conn, ts)


@router.get("/projects/{project_id}/test-sets", response_model=list[TestSetOut])
def list_test_sets(project_id: str, p: Principal = Depends(get_principal)) -> list[TestSetOut]:
    with tenant_tx(p.org_id) as conn:
        get_project(conn, p, project_id)
        return [_ts_out(conn, r) for r in rows(conn, "SELECT * FROM test_sets WHERE project_id = :p "
                                                     "ORDER BY created_at DESC", {"p": project_id})]


@router.get("/test-sets/{test_set_id}", response_model=TestSetDetail)
def read_test_set(test_set_id: str, p: Principal = Depends(get_principal)) -> TestSetDetail:
    """The review screen: each drafted question beside its source passage."""
    with tenant_tx(p.org_id) as conn:
        row = get_owned(conn, p, "test_sets", "test_set_id", test_set_id, "Test set")
        return _ts_out(conn, row, TestSetDetail, cases=_cases(conn, test_set_id))


@router.post("/test-sets/{test_set_id}/test-cases", response_model=TestCaseOut, status_code=status.HTTP_201_CREATED)
def add_case(test_set_id: str, body: TestCaseIn, p: Principal = Depends(get_principal)) -> TestCaseOut:
    with tenant_tx(p.org_id) as conn:
        ts = get_owned(conn, p, "test_sets", "test_set_id", test_set_id, "Test set")
        _editable(ts)
        pos = one(conn, "SELECT coalesce(max(position), -1) + 1 AS n FROM test_cases WHERE test_set_id = :t", {"t": test_set_id})["n"]
        row = one(conn, """INSERT INTO test_cases (org_id, test_set_id, position, question, reference_answer, evidence,
                                                   source_document_id, origin, review_status)
                           VALUES (:o, :t, :p, :q, :a, :e, :d, 'manual', 'approved') RETURNING test_case_id""",
                  {"o": p.org_id, "t": test_set_id, "p": pos, "q": body.question, "a": body.reference_answer,
                   "e": body.evidence, "d": str(body.source_document_id) if body.source_document_id else None})
        return next(c for c in _cases(conn, test_set_id) if c.test_case_id == row["test_case_id"])


@router.patch("/test-cases/{test_case_id}", response_model=TestCaseOut)
def edit_case(test_case_id: str, body: TestCasePatch, p: Principal = Depends(get_principal)) -> TestCaseOut:
    """Edit, approve or delete a question. Edits to the text mark it as human-edited."""
    with tenant_tx(p.org_id) as conn:
        tc = one(conn, "SELECT * FROM test_cases WHERE test_case_id = :c", {"c": test_case_id})
        if not tc:
            raise HTTPException(404, "Test case not found")
        ts = get_owned(conn, p, "test_sets", "test_set_id", str(tc["test_set_id"]), "Test set")
        _editable(ts)
        changes = body.model_dump(exclude_unset=True)
        text_edit = any(k in changes and changes[k] != tc[k] for k in ("question", "reference_answer", "evidence"))
        merged = {**tc, **changes}
        execute(conn, """UPDATE test_cases SET question = :q, reference_answer = :a, evidence = :e, review_status = :s,
                         in_ci_subset = :ci, edited = edited OR :ed, updated_at = now() WHERE test_case_id = :c""",
                {"q": merged["question"], "a": merged["reference_answer"], "e": merged["evidence"],
                 "s": merged["review_status"], "ci": merged["in_ci_subset"], "ed": text_edit, "c": test_case_id})
        return next(c for c in _cases(conn, str(tc["test_set_id"])) if str(c.test_case_id) == test_case_id)


@router.post("/test-sets/{test_set_id}/approve-all", response_model=TestSetOut)
def approve_all(test_set_id: str, p: Principal = Depends(get_principal)) -> TestSetOut:
    with tenant_tx(p.org_id) as conn:
        ts = get_owned(conn, p, "test_sets", "test_set_id", test_set_id, "Test set")
        _editable(ts)
        execute(conn, "UPDATE test_cases SET review_status = 'approved', updated_at = now() "
                      "WHERE test_set_id = :t AND review_status = 'pending'", {"t": test_set_id})
        return _ts_out(conn, ts)


@router.post("/test-sets/{test_set_id}/freeze", response_model=TestSetOut)
def freeze(test_set_id: str, p: Principal = Depends(get_principal)) -> TestSetOut:
    """Lock the set as a version. Every run of this version answers exactly the same questions."""
    with tenant_tx(p.org_id) as conn:
        ts = get_owned(conn, p, "test_sets", "test_set_id", test_set_id, "Test set")
        _editable(ts)
        counts = _counts(conn, test_set_id)
        if counts["pending"]:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"{counts['pending']} questions still need review: approve or delete each before freezing.")
        if not counts["approved"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "Approve at least one question before freezing.")
        if not counts["ci_subset"]:
            # Flag the first N approved questions as the fixed CI subset.
            n = one(conn, "SELECT (gate_config->>'ci_subset')::int AS n FROM projects WHERE project_id = :p",
                    {"p": ts["project_id"]})["n"] or 20
            execute(conn, """UPDATE test_cases SET in_ci_subset = true WHERE test_case_id IN (
                               SELECT test_case_id FROM test_cases WHERE test_set_id = :t AND review_status = 'approved'
                               ORDER BY position LIMIT :n)""", {"t": test_set_id, "n": n})
        row = one(conn, "UPDATE test_sets SET status = 'frozen', frozen_at = now() WHERE test_set_id = :t RETURNING *",
                  {"t": test_set_id})
        return _ts_out(conn, row)


@router.post("/test-sets/{test_set_id}/new-version", response_model=TestSetOut, status_code=status.HTTP_201_CREATED)
def new_version(test_set_id: str, p: Principal = Depends(get_principal)) -> TestSetOut:
    """Copy a frozen set into an editable draft with the next version number."""
    with tenant_tx(p.org_id) as conn:
        ts = get_owned(conn, p, "test_sets", "test_set_id", test_set_id, "Test set")
        v = one(conn, "SELECT max(version) AS v FROM test_sets WHERE project_id = :p AND name = :n",
                {"p": ts["project_id"], "n": ts["name"]})["v"]
        row = one(conn, """INSERT INTO test_sets (org_id, project_id, document_set_id, name, version, status, parent_id, drafted_by)
                           VALUES (:o, :p, :d, :n, :v, 'draft', :parent, :b) RETURNING *""",
                  {"o": p.org_id, "p": ts["project_id"], "d": ts["document_set_id"], "n": ts["name"], "v": (v or 1) + 1,
                   "parent": test_set_id, "b": ts["drafted_by"]})
        execute(conn, """INSERT INTO test_cases (org_id, test_set_id, position, question, reference_answer, evidence,
                                                 source_document_id, review_status, origin, edited, in_ci_subset)
                         SELECT org_id, :new, position, question, reference_answer, evidence, source_document_id,
                                review_status, origin, edited, in_ci_subset
                         FROM test_cases WHERE test_set_id = :old AND review_status <> 'deleted'""",
                {"new": row["test_set_id"], "old": test_set_id})
        return _ts_out(conn, row)
