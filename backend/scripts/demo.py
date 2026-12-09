"""The Kubernetes demo, from the command line (this is what `make eval` runs).

    uv run python -m scripts.demo seed            # project + docs + index + draft exam (pending review)
    uv run python -m scripts.demo run             # run the frozen exam over every setup, print the scoreboard
    uv run python -m scripts.demo seed --approve-all --freeze   # skip the human review (not recommended)

Jobs run in this process (no Redis worker needed). Review the exam in the web app before
trusting the numbers: until a person approves the questions, they are an LLM's draft.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("INLINE_JOBS", "true")

from app.config import REPO_ROOT, get_settings  # noqa: E402
from app.db import execute, one, rows, tenant_tx  # noqa: E402
from app.migrate import migrate  # noqa: E402

DOCS = REPO_ROOT / "data" / "k8s-docs"
TESTSET = REPO_ROOT / "data" / "k8s_testset.json"
PROJECT = "Kubernetes docs (demo)"


def principal():
    from app.auth import Principal, _ensure_membership

    s = get_settings()
    org_id, role = _ensure_membership(s.dev_user_id, s.dev_user_email, None)
    return Principal(org_id=org_id, user_id=s.dev_user_id, email=s.dev_user_email, role=role)


def k8s_url(rel: str) -> str:
    path = rel.removeprefix("concepts/").removesuffix(".md").removesuffix("_index").rstrip("/")
    return f"https://kubernetes.io/docs/concepts/{path}/".replace("//", "/").replace("https:/", "https://")


def seed(approve_all: bool, freeze: bool) -> None:
    from app.api.documents import store_files
    from app.api.projects import create_project
    from app.api.test_sets import approve_all as approve, freeze as do_freeze, import_test_set
    from app.schemas import ProjectIn, TestSetImport
    from app.workers.ingest import ingest_document_set

    migrate(verbose=False)
    p = principal()
    with tenant_tx(p.org_id) as conn:
        proj = one(conn, "SELECT project_id FROM projects WHERE name = :n", {"n": PROJECT})
    if proj:
        project_id = str(proj["project_id"])
        print(f"project exists: {project_id}")
    else:
        project_id = str(create_project(ProjectIn(name=PROJECT, description=(
            "Sample data: the Kubernetes concepts docs (CC BY 4.0). A public test track; nothing about the "
            "method depends on it.")), p).project_id)
        print(f"created project {project_id}")

    files = sorted(DOCS.rglob("*.md"))
    payload = [(str(f.relative_to(DOCS)), f.read_bytes(), k8s_url(str(f.relative_to(DOCS)))) for f in files]
    with tenant_tx(p.org_id) as conn:
        ds = one(conn, "SELECT document_set_id FROM document_sets WHERE project_id = :p AND name = 'Kubernetes concepts'",
                 {"p": project_id})
        if not ds:
            ds = one(conn, "INSERT INTO document_sets (org_id, project_id, name, source_type, source_uri) "
                           "VALUES (:o, :p, 'Kubernetes concepts', 'local', 'github:kubernetes/website/content/en/docs/concepts') "
                           "RETURNING document_set_id", {"o": p.org_id, "p": project_id})
        ds_id = str(ds["document_set_id"])
        stats = store_files(conn, p.org_id, ds_id, payload)
    print(f"documents: {stats}")
    t0 = time.time()
    ingest_document_set(p.org_id, ds_id)
    with tenant_tx(p.org_id) as conn:
        idx = rows(conn, "SELECT cc.chunk_size, i.embedding_model, i.status, i.n_chunks FROM indexes i "
                         "JOIN chunk_configs cc USING (chunk_config_id) WHERE i.document_set_id = :d", {"d": ds_id})
    for i in idx:
        print(f"  index chunk={i['chunk_size']:<5} {i['embedding_model']:<32} {i['status']:<8} {i['n_chunks']} chunks")
    print(f"indexed in {time.time() - t0:.1f}s")

    data = json.loads(TESTSET.read_text())
    with tenant_tx(p.org_id) as conn:
        ts = one(conn, "SELECT test_set_id, status FROM test_sets WHERE project_id = :p AND name = :n ORDER BY version DESC LIMIT 1",
                 {"p": project_id, "n": data["name"]})
    if not ts:
        body = TestSetImport(document_set_id=ds_id, name=data["name"], drafted_by=data.get("drafted_by"), cases=[
            {"question": c["question"], "reference_answer": c["reference_answer"], "evidence": c["evidence"],
             "source_filename": c["source_filename"], "in_ci_subset": bool(c.get("ci"))} for c in data["cases"]])
        ts_out = import_test_set(project_id, body, p)
        ts = {"test_set_id": ts_out.test_set_id, "status": ts_out.status}
        print(f"imported {len(data['cases'])} draft questions into test set {ts['test_set_id']} (pending review)")
    ts_id = str(ts["test_set_id"])
    if approve_all and ts["status"] != "frozen":
        approve(ts_id, p)
        print("approved every pending question (review skipped)")
    if freeze and ts["status"] != "frozen":
        do_freeze(ts_id, p)
        print("froze the test set")


def run(subset: int | None, trigger: str) -> int:
    from app.api.runs import create_run, read_run
    from app.schemas import RunIn

    p = principal()
    with tenant_tx(p.org_id) as conn:
        proj = one(conn, "SELECT project_id FROM projects WHERE name = :n", {"n": PROJECT})
    if not proj:
        print("Run `seed` first.")
        return 1
    t0 = time.time()
    r = create_run(RunIn(project_id=proj["project_id"], subset=subset, trigger=trigger), p)
    r = read_run(str(r.run_id), p)
    print(f"run {r.run_id}: {r.status} in {time.time() - t0:.0f}s, {r.tokens_used} tokens, ${r.cost_usd:.4f}")
    print_scoreboard(r.summary or {})
    return 0 if r.status == "completed" else 1


def print_scoreboard(summary: dict) -> None:
    basis = summary.get("quality_basis", [])
    print(f"\nquality = mean of {', '.join(basis)}   judge: {summary.get('judge_model') or 'none (offline mode)'}")
    cols = ["hit_rate", "mrr", "answer_f1", "context_recall", "context_precision", "faithfulness", "answer_relevancy"]
    shown = [c for c in cols if any(c in s["metrics"] for s in summary.get("setups", []))]
    print(f"{'#':<3}{'setup':<24}{'quality':>8}" + "".join(f"{c[:12]:>13}" for c in shown) + f"{'p95 ms':>9}{'₹/question':>12}")
    for s in summary.get("setups", []):
        vals = "".join(f"{s['metrics'].get(c, {}).get('mean', float('nan')):>13.3f}" for c in shown)
        q = s["quality"] if s["quality"] is not None else float("nan")
        print(f"{s['rank']:<3}{s['name']:<24}{q:>8.3f}{vals}{s['latency_p95_ms'] or 0:>9}{s['cost_per_question_inr'] or 0:>12.4f}")
    print(f"\nrecommendation: {summary.get('recommendation')}")
    for i in summary.get("insights", []):
        print(f"  - {i['text']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--approve-all", action="store_true")
    s.add_argument("--freeze", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--subset", type=int)
    r.add_argument("--trigger", default="cli")
    a = ap.parse_args()
    if a.cmd == "seed":
        seed(a.approve_all, a.freeze)
        sys.exit(0)
    sys.exit(run(a.subset, a.trigger))
