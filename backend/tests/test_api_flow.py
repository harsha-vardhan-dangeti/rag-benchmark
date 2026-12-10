"""The whole product loop through the HTTP API: upload -> index -> import exam -> review -> freeze
-> run -> scoreboard -> baseline -> CI token -> gate. Jobs run inline; models are the local ones."""

from fastapi.testclient import TestClient

from app.main import app

DOCS = {
    "pods.md": "---\ntitle: Pods\n---\n# Pods\n\nA Pod is the smallest deployable unit. A Pod is granted a term to "
               "terminate gracefully, which defaults to 30 seconds.\n\nPods share network namespaces.",
    "jobs.md": "# Jobs\n\nA Job creates Pods until a number of them succeed. The backoffLimit is set by default to 6 "
               "retries before the Job is marked failed.\n\nCronJobs create Jobs on a schedule.",
    "services.md": "<html><head><title>Services</title></head><body><h1>Services</h1><p>NodePort Services use a port "
                   "range that defaults to 30000-32767.</p><p>ClusterIP is the default Service type.</p></body></html>",
}
CASES = [
    ("How long is the default termination grace period?", "30 seconds.", "which defaults to 30 seconds", "pods.md"),
    ("What is the default backoffLimit of a Job?", "6.", "The backoffLimit is set by default to 6", "jobs.md"),
    ("What is the default NodePort range?", "30000-32767.", "port range that defaults to 30000-32767", "services.md"),
]


def test_full_loop(monkeypatch):
    c = TestClient(app)
    assert c.get("/me").json()["offline_mode"] is True

    project = c.post("/projects", json={"name": "pytest project"}).json()
    pid = project["project_id"]
    setups = c.get(f"/projects/{pid}/setups").json()
    assert len(setups) == 4  # the four presets

    r = c.post(f"/projects/{pid}/document-sets", data={"name": "docs"},
               files=[("files", (n, body.encode(), "text/plain")) for n, body in DOCS.items()])
    assert r.status_code == 202
    ds_id = r.json()["id"]
    assert c.get(f"/jobs/{r.json()['job_id']}").json()["status"] == "done"
    ds = c.get(f"/document-sets/{ds_id}").json()
    assert ds["status"] == "ready" and ds["n_documents"] == 3
    assert {i["chunk_size"] for i in ds["indexes"]} == {512, 1024}
    assert all(i["status"] == "ready" for i in ds["indexes"])
    assert any(d["title"] == "Services" for d in ds["documents"])

    # Re-upload one unchanged and one changed file: only the changed one is re-parsed.
    r = c.post(f"/document-sets/{ds_id}/files", files=[
        ("files", ("pods.md", DOCS["pods.md"].encode(), "text/plain")),
        ("files", ("jobs.md", (DOCS["jobs.md"] + "\n\nEdited.").encode(), "text/plain")),
    ])
    assert r.status_code == 202

    ts = c.post(f"/projects/{pid}/test-sets/import", json={
        "document_set_id": ds_id, "name": "exam",
        "cases": [{"question": q, "reference_answer": a, "evidence": e, "source_filename": f} for q, a, e, f in CASES],
    }).json()
    tsid = ts["test_set_id"]
    assert ts["counts"]["pending"] == 3

    # Runs refuse an unfrozen exam; freezing refuses unreviewed questions.
    assert c.post("/runs", json={"project_id": pid, "test_set_id": tsid}).status_code == 409
    assert c.post(f"/test-sets/{tsid}/freeze").status_code == 409

    detail = c.get(f"/test-sets/{tsid}").json()
    first = detail["cases"][0]
    assert first["source_excerpt"] and "30 seconds" in first["source_excerpt"]
    edited = c.patch(f"/test-cases/{first['test_case_id']}",
                     json={"question": "What is the default Pod termination grace period?", "review_status": "approved"}).json()
    assert edited["edited"] and edited["review_status"] == "approved"
    for case in detail["cases"][1:]:
        c.patch(f"/test-cases/{case['test_case_id']}", json={"review_status": "approved"})
    frozen = c.post(f"/test-sets/{tsid}/freeze").json()
    assert frozen["status"] == "frozen" and frozen["counts"]["ci_subset"] == 3
    assert c.patch(f"/test-cases/{first['test_case_id']}", json={"question": "changed?"}).status_code == 409

    run = c.post("/runs", json={"project_id": pid}).json()
    run = c.get(f"/runs/{run['run_id']}").json()
    assert run["status"] == "completed", run["error"]
    summary = run["summary"]
    assert len(summary["setups"]) == 4 and summary["quality_basis"] == ["hit_rate", "mrr"]
    assert summary["setups"][0]["metrics"]["hit_rate"]["mean"] == 1.0
    assert run["snapshot"]["test_set"]["version"] == 1
    # The run's background job follows the run to the end.
    assert run["job_id"] and c.get(f"/jobs/{run['job_id']}").json()["status"] == "done"

    page = c.get(f"/runs/{run['run_id']}/results", params={"limit": 5, "sort": "worst"}).json()
    assert page["total"] == 12 and len(page["items"]) == 5
    assert page["items"][0]["contexts"] and page["items"][0]["answer"]

    # Baseline, then a CI run through a project-scoped API token.
    assert c.post(f"/projects/{pid}/baselines", json={"run_id": run["run_id"]}).status_code == 200
    token = c.post("/settings/api-tokens", json={"project_id": pid, "name": "ci"}).json()["token"]
    ci = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert ci.get("/settings").status_code == 403  # tokens cannot reach settings
    ci_run = ci.post("/runs", json={"project_id": pid, "trigger": "ci", "git_sha": "abc123"}).json()
    gate = ci.post(f"/runs/{ci_run['run_id']}/gate").json()
    assert gate["passed"], gate["reasons"]
    assert any(ch["kind"] == "baseline" and ch["metric"] == "hit_rate" for ch in gate["checks"])

    history = c.get(f"/projects/{pid}/history").json()
    assert len(history) == 8

    # The monthly token limit stops a run that is already going, at its next batch...
    import app.workers.evaluate as evaluate
    from app.limits import MonthlyUsage

    monkeypatch.setattr(evaluate, "monthly_usage", lambda conn, org_id: MonthlyUsage(used=5_000, limit=1_000))
    stopped = c.get(f"/runs/{c.post('/runs', json={'project_id': pid}).json()['run_id']}").json()
    assert stopped["status"] == "budget_exceeded" and "monthly token limit" in stopped["error"]
    job = c.get(f"/jobs/{stopped['job_id']}").json()
    assert job["status"] == "failed" and "monthly token limit" in job["error"]
    monkeypatch.undo()

    # ...and refuses new runs and drafting once this month's usage reaches it.
    from app.db import execute, tenant_tx

    org_id = c.get("/me").json()["org_id"]
    c.put("/settings", json={"default_token_budget": 2_000_000, "monthly_token_limit": 1_000})
    with tenant_tx(org_id) as conn:
        execute(conn, "INSERT INTO usage_events (org_id, project_id, kind, model, tokens) VALUES (:o, :p, 'answer', 'test', 1000)",
                {"o": org_id, "p": pid})
    assert c.get("/settings").json()["tokens_this_month"] >= 1_000
    refused = c.post("/runs", json={"project_id": pid})
    assert refused.status_code == 409 and "monthly token limit" in refused.json()["detail"]
    refused = c.post(f"/projects/{pid}/test-sets/draft", json={"document_set_id": ds_id, "name": "more"})
    assert refused.status_code == 409 and "monthly token limit" in refused.json()["detail"]
    c.put("/settings", json={"default_token_budget": 2_000_000, "monthly_token_limit": None})

    # The token cannot reach another project.
    other = c.post("/projects", json={"name": "pytest other"}).json()
    assert ci.get(f"/projects/{other['project_id']}").status_code == 403

    assert c.delete(f"/projects/{pid}").status_code == 204
    assert c.delete(f"/projects/{other['project_id']}").status_code == 204
