"""GET /runs/{run_id}/compare: two setups of one run, grouped by pass/fail."""

import json
import os
import uuid

from fastapi.testclient import TestClient

from app.db import admin_tx, one
from app.main import app


def _ctx(relevant):
    return [{"text": "passage", "relevant": relevant}, {"text": "other", "relevant": None if relevant is None else False}]


def _seed(org_id) -> dict:
    """A finished run with setups "A: small" and "B: hybrid" over three questions:
    q1 only A passes, q2 only B passes, q3 both pass (and has no evidence quote).
    Setup A is renamed afterwards, so the run's snapshot holds the only record of its old name."""
    def ins(conn, sql, params):
        return one(conn, sql + " RETURNING *", {"o": org_id, **params})

    with admin_tx() as conn:
        p = ins(conn, "INSERT INTO projects (org_id, name) VALUES (:o, 'cmp')", {})["project_id"]
        ds = ins(conn, "INSERT INTO document_sets (org_id, project_id, name) VALUES (:o, :p, 'docs')", {"p": p})["document_set_id"]
        ts = ins(conn, "INSERT INTO test_sets (org_id, project_id, document_set_id, name, status) "
                       "VALUES (:o, :p, :d, 'exam', 'frozen')", {"p": p, "d": ds})["test_set_id"]
        cases = []
        for pos, evidence in ((1, "quote one"), (2, "quote two"), (3, None)):
            cases.append(ins(conn, "INSERT INTO test_cases (org_id, test_set_id, position, question, reference_answer, "
                                   "evidence, review_status) VALUES (:o, :t, :pos, :q, 'ref', :e, 'approved')",
                             {"t": ts, "pos": pos, "q": f"question {pos}", "e": evidence})["test_case_id"])
        cfg = json.dumps({"chunk_size": 256, "top_k": 2})
        a = ins(conn, "INSERT INTO setups (org_id, project_id, name, config) VALUES (:o, :p, 'A: small', CAST(:c AS jsonb))",
                {"p": p, "c": cfg})["setup_id"]
        b = ins(conn, "INSERT INTO setups (org_id, project_id, name, config) VALUES (:o, :p, 'B: hybrid', CAST(:c AS jsonb))",
                {"p": p, "c": cfg})["setup_id"]
        snapshot = json.dumps({"setups": {str(a): {"name": "A: small"}, str(b): {"name": "B: hybrid"}}})
        run = ins(conn, "INSERT INTO runs (org_id, project_id, test_set_id, setup_ids, status, token_budget, snapshot) "
                        "VALUES (:o, :p, :t, CAST(:s AS uuid[]), 'completed', 1000, CAST(:snap AS jsonb))",
                  {"p": p, "t": ts, "s": "{" + f"{a},{b}" + "}", "snap": snapshot})["run_id"]
        outcomes = {  # (setup, case index): (hit_rate, mrr, relevant)
            (a, 0): (1, 1, True), (b, 0): (0, 0, False),
            (a, 1): (0, 0, False), (b, 1): (1, 1, True),
            (a, 2): (1, 1, None), (b, 2): (1, 1, None),
        }
        for (sid, i), (hr, mrr, rel) in outcomes.items():
            ins(conn, "INSERT INTO run_results (org_id, run_id, setup_id, test_case_id, answer, contexts, scores, "
                      "latency_ms, cost_usd) VALUES (:o, :r, :s, :c, 'an answer', CAST(:ctx AS jsonb), "
                      "CAST(:sc AS jsonb), 120, 0.001)",
                {"r": run, "s": sid, "c": cases[i], "ctx": json.dumps(_ctx(rel)),
                 "sc": json.dumps({"hit_rate": hr, "mrr": mrr})})
        conn.exec_driver_sql("UPDATE setups SET name = 'renamed' WHERE setup_id = %s", (a,))
    return {"run": str(run), "a": str(a), "b": str(b)}


def _seed_run(c: TestClient) -> dict:
    c.get("/me")  # creates the dev user's org on first use
    with admin_tx() as conn:
        org = one(conn, "SELECT org_id FROM members WHERE user_id = :u", {"u": os.environ["DEV_USER_ID"]})["org_id"]
    return _seed(org)


def _seed_run_in_new_org() -> dict:
    with admin_tx() as conn:
        org = one(conn, "INSERT INTO orgs (name) VALUES (:n) RETURNING org_id",
                  {"n": f"pytest-cmp-{uuid.uuid4().hex[:6]}"})["org_id"]
    return _seed(org)


def test_summary_without_group():
    c = TestClient(app); s = _seed_run(c)
    r = c.get(f"/runs/{s['run']}/compare", params={"a": s["a"], "b": s["b"]})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["counts"] == {"only_a": 1, "only_b": 1, "both_fail": 0, "both_pass": 1}
    assert body["summary"]["compared"] == 3
    assert body["summary"]["a"]["name"] == "A: small"          # snapshot name, not "renamed"
    assert body["summary"]["a"]["cost_inr_per_q"] is not None
    assert body["items"] == [] and body["group"] is None and body["total"] == 0


def test_group_items_and_paging():
    c = TestClient(app); s = _seed_run(c)
    q = {"a": s["a"], "b": s["b"], "group": "both_pass"}
    body = c.get(f"/runs/{s['run']}/compare", params=q).json()
    assert body["total"] == 1 and body["items"][0]["a"]["evidence_rank"] is None
    assert body["items"][0]["evidence"] is None
    only_a = c.get(f"/runs/{s['run']}/compare", params={**q, "group": "only_a"}).json()
    assert only_a["items"][0]["a"]["evidence_rank"] == 1 and only_a["items"][0]["b"]["evidence_rank"] is None
    past = c.get(f"/runs/{s['run']}/compare", params={**q, "offset": 5}).json()
    assert past["total"] == 1 and past["items"] == []


def test_same_setup_twice_is_422():
    c = TestClient(app); s = _seed_run(c)
    r = c.get(f"/runs/{s['run']}/compare", params={"a": s["a"], "b": s["a"]})
    assert r.status_code == 422 and r.json()["detail"] == "Pick two different setups."


def test_setup_not_in_run_is_422():
    c = TestClient(app); s = _seed_run(c)
    r = c.get(f"/runs/{s['run']}/compare", params={"a": s["a"], "b": str(uuid.uuid4())})
    assert r.status_code == 422 and r.json()["detail"] == "That setup has no results in this run."


def test_other_orgs_run_is_404():
    c = TestClient(app); other = _seed_run_in_new_org()
    r = c.get(f"/runs/{other['run']}/compare", params={"a": other["a"], "b": other["b"]})
    assert r.status_code == 404
