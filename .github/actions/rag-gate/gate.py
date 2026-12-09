"""Start a CI run, wait for it, apply the quality gate, and write a job summary.

Standard library only, so it runs on any GitHub runner with Python 3.
Exit codes: 0 gate passed, 1 gate failed, 2 the run could not be completed.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

API = os.environ["RAG_API_URL"].rstrip("/")
TOKEN = os.environ["RAG_API_TOKEN"]
PROJECT = os.environ["RAG_PROJECT_ID"]
APP = os.environ.get("RAG_APP_URL", "").rstrip("/")
SUBSET = os.environ.get("RAG_SUBSET") or None
TIMEOUT = float(os.environ.get("RAG_TIMEOUT_MINUTES") or 20) * 60
FINAL = {"completed", "failed", "budget_exceeded"}
LABELS = {
    "context_recall": "Context recall", "context_precision": "Context precision", "faithfulness": "Faithfulness",
    "answer_relevancy": "Answer relevancy", "hit_rate": "Hit rate", "mrr": "MRR", "answer_f1": "Answer F1",
}


def call(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{API}{path}", method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "rag-gate-action"},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            if e.code >= 500 and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            fail(f"{method} {path} returned {e.code}: {detail}")
        except urllib.error.URLError as e:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            fail(f"Could not reach {API}: {e.reason}")
    raise AssertionError("unreachable")


def fail(msg: str, code: int = 2) -> None:
    print(f"::error title=RAG gate::{msg}")
    summary(f"## RAG quality gate could not run\n\n{msg}\n")
    sys.exit(code)


def summary(md: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(md)


def output(name: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{name}={value}\n")


def fmt(v) -> str:
    return "–" if v is None else f"{v:.3f}"


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    body = {"project_id": PROJECT, "trigger": "ci", "git_sha": os.environ.get("RAG_GIT_SHA") or None,
            "git_ref": os.environ.get("RAG_GIT_REF") or None}
    if SUBSET:
        body["subset"] = int(SUBSET)
    run = call("POST", "/runs", body)
    run_id = run["run_id"]
    output("run-id", run_id)
    link = f"{APP}/projects/{PROJECT}/runs/{run_id}" if APP else None
    print(f"Started run {run_id}" + (f": {link}" if link else ""))

    deadline = time.monotonic() + TIMEOUT
    last = None
    while run["status"] not in FINAL:
        if time.monotonic() > deadline:
            fail(f"Run {run_id} did not finish within {TIMEOUT / 60:.0f} minutes (status: {run['status']}).")
        time.sleep(5)
        run = call("GET", f"/runs/{run_id}")
        progress = f"{run['jobs_done']}/{run['jobs_total']}"
        if progress != last:
            print(f"  {run['status']}: {progress} batches")
            last = progress

    if run["status"] == "failed":
        fail(f"Run {run_id} failed: {run.get('error') or 'no error message'}")

    gate = call("POST", f"/runs/{run_id}/gate")
    passed = bool(gate["passed"])
    output("passed", "true" if passed else "false")
    s = run.get("summary") or {}
    basis = s.get("quality_basis") or []

    md = [f"## {'✅ RAG quality gate passed' if passed else '❌ RAG quality gate failed'}\n"]
    md.append(f"{s.get('n_questions', '?')} questions, commit `{(body['git_sha'] or '')[:7]}`."
              + (f" [Open the scoreboard]({link})." if link else "") + "\n")
    if gate["reasons"]:
        md.append("### Why it failed\n")
        md += [f"- {r}" for r in gate["reasons"]]
        md.append("")
    if s.get("setups"):
        cols = basis + ["hit_rate", "mrr"] if "hit_rate" not in basis else basis
        md.append("### Scoreboard\n")
        md.append("| Rank | Setup | Quality | " + " | ".join(LABELS.get(c, c) for c in cols) + " | p95 |")
        md.append("|---|---|---|" + "---|" * len(cols) + "---|")
        for row in s["setups"]:
            mark = " (recommended)" if row["setup_id"] == s.get("recommended_setup_id") else ""
            vals = " | ".join(fmt((row["metrics"].get(c) or {}).get("mean")) for c in cols)
            p95 = row.get("latency_p95_ms")
            md.append(f"| {row['rank']} | {row['name']}{mark} | {fmt(row['quality'])} | {vals} | "
                      f"{'–' if p95 is None else str(p95) + ' ms'} |")
        md.append("")
    if gate["worst_questions"]:
        md.append("<details><summary>Lowest-scoring questions</summary>\n")
        for w in gate["worst_questions"]:
            md.append(f"- **{w['quality']:.2f}** {w['setup']}: {w['question']}")
        md.append("\n</details>\n")
    summary("\n".join(md) + "\n")

    for r in gate["reasons"]:
        print(f"::error title=RAG gate::{r}")
    print("Gate passed." if passed else "Gate failed.")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
