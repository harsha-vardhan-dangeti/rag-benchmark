"""The Kubernetes demo, from the command line (this is what `make eval` runs).

    uv run python -m scripts.demo seed            # project + docs + index + draft exam (pending review)
    uv run python -m scripts.demo run             # run the frozen exam over every setup, print the scoreboard
    uv run python -m scripts.demo seed --approve-all --freeze   # skip the human review (not recommended)

Jobs run in this process (no Redis worker needed). Review the exam in the web app before
trusting the numbers: until a person approves the questions, they are an LLM's draft.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

os.environ.setdefault("INLINE_JOBS", "true")

from app.config import get_settings  # noqa: E402
from app.db import one, rows, tenant_tx  # noqa: E402
from app.demo import find_project, load_demo  # noqa: E402
from app.migrate import migrate  # noqa: E402


def principal():
    from app.auth import Principal, _ensure_membership

    s = get_settings()
    org_id, role = _ensure_membership(s.dev_user_id, s.dev_user_email, None)
    return Principal(org_id=org_id, user_id=s.dev_user_id, email=s.dev_user_email, role=role)


def seed(approve_all: bool, freeze: bool) -> None:
    from app.api.test_sets import approve_all as approve, freeze as do_freeze

    migrate(verbose=False)
    p = principal()
    t0 = time.time()
    project_id, created = load_demo(p)  # jobs run inline here, so indexing is done when this returns
    print(f"{'created' if created else 'reused'} project {project_id} in {time.time() - t0:.1f}s")
    with tenant_tx(p.org_id) as conn:
        idx = rows(conn, "SELECT cc.chunk_size, i.embedding_model, i.status, i.n_chunks FROM indexes i "
                         "JOIN chunk_configs cc USING (chunk_config_id) JOIN document_sets d USING (document_set_id) "
                         "WHERE d.project_id = :p", {"p": project_id})
        ts = one(conn, "SELECT test_set_id, status FROM test_sets WHERE project_id = :p ORDER BY version DESC LIMIT 1",
                 {"p": project_id})
    for i in idx:
        print(f"  index chunk={i['chunk_size']:<5} {i['embedding_model']:<32} {i['status']:<8} {i['n_chunks']} chunks")
    ts_id = str(ts["test_set_id"])
    print(f"test set {ts_id}: {ts['status']}")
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
    project_id = find_project(p)
    if not project_id:
        print("Run `seed` first.")
        return 1
    t0 = time.time()
    r = create_run(RunIn(project_id=project_id, subset=subset, trigger=trigger), p)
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
