"""Eval worker: draft test questions, run the exam, judge answers, build the report.

A run is split into one job per (setup, batch of questions), so jobs retry independently and
the token budget is checked between batches. A judge failure on one question is stored as a
missing score rather than failing the run.
"""

from __future__ import annotations

import random
import time
import traceback
from datetime import datetime, timezone
from typing import Any

from app.config import get_settings
from app.db import execute, one, rows, tenant_tx
from app.evaluation.judge import make_judge
from app.evaluation.metrics import answer_f1, evidence_in_chunk, hit_rate, mrr, relevance_flags
from app.evaluation.report import summarize
from app.jobqueue import EVAL, enqueue, set_job, set_run_job
from app.keys import llm_for_org
from app.limits import monthly_usage
from app.llm.adapter import LLMError, Usage, UsageMeter, split_model
from app.rag.answer import answer as answer_question
from app.rag.retrieval import retrieve
from app.workers.ingest import record_usage

BATCH_SIZE = 10


# ---------------------------------------------------------------- drafting test sets

DRAFT_SYSTEM = (
    "You write exam questions that test a document question-answering bot. Given one passage, write one "
    "question a real user might ask that this passage answers, a short correct reference answer, and the "
    "exact sentence from the passage that supports it. The evidence must be copied verbatim from the passage. "
    'Reply as JSON: {"question": str, "answer": str, "evidence": str}. '
    'If the passage has no answerable fact (navigation, boilerplate), reply {"skip": true}.'
)


def draft_test_set(org_id: str, test_set_id: str, n_questions: int, job_id: str | None = None) -> None:
    set_job(org_id, job_id, "running")
    llm = llm_for_org(org_id)
    meter = UsageMeter()
    project_id = None
    try:
        model = llm.default_answer_model()
        if split_model(model)[0] != "openai":
            raise LLMError("Drafting questions needs an LLM. Add an OpenAI key in Settings, or import a test set.")
        with tenant_tx(org_id) as conn:
            ts = one(conn, "SELECT * FROM test_sets WHERE test_set_id = :t", {"t": test_set_id})
            project_id = str(ts["project_id"])
            # Sample from the smallest-chunk index: at most two chunks per document.
            idx = one(conn, """
                SELECT i.chunk_config_id, i.embedding_model FROM indexes i
                JOIN chunk_configs cc ON cc.chunk_config_id = i.chunk_config_id
                WHERE i.document_set_id = :d AND i.status = 'ready' ORDER BY cc.chunk_size LIMIT 1""",
                      {"d": ts["document_set_id"]})
            if not idx:
                raise RuntimeError("The document set has no ready index yet.")
            chunks = rows(conn, """
                SELECT chunk_id, document_id, text, n_tokens FROM chunks
                WHERE document_set_id = :d AND chunk_config_id = :c AND embedding_model = :m AND n_tokens >= 80""",
                          {"d": ts["document_set_id"], "c": idx["chunk_config_id"], "m": idx["embedding_model"]})
        rng = random.Random(test_set_id)
        by_doc: dict[str, list[dict[str, Any]]] = {}
        for c in chunks:
            by_doc.setdefault(str(c["document_id"]), []).append(c)
        sample: list[dict[str, Any]] = []
        for doc_chunks in by_doc.values():
            sample.extend(rng.sample(doc_chunks, min(2, len(doc_chunks))))
        rng.shuffle(sample)
        position = 0
        for c in sample:
            if position >= n_questions:
                break
            try:
                data, usage = llm.chat_json(model, [
                    {"role": "system", "content": DRAFT_SYSTEM},
                    {"role": "user", "content": f"Passage:\n{c['text']}"},
                ], temperature=0.3, max_tokens=400)
                meter.add("draft", usage)
            except Exception:  # noqa: BLE001 - skip a passage the model choked on
                continue
            if data.get("skip") or not data.get("question") or not data.get("answer"):
                continue
            evidence = (data.get("evidence") or "").strip()
            if not evidence or not evidence_in_chunk(evidence, c["text"]):
                continue  # evidence must really come from the passage
            with tenant_tx(org_id) as conn:
                execute(conn, """
                    INSERT INTO test_cases (org_id, test_set_id, position, question, reference_answer, evidence,
                                            source_document_id, origin, in_ci_subset)
                    VALUES (:o, :t, :p, :q, :a, :e, :d, 'llm', :ci)""",
                        {"o": org_id, "t": test_set_id, "p": position, "q": data["question"].strip(),
                         "a": data["answer"].strip(), "e": evidence, "d": c["document_id"], "ci": position < 20})
            position += 1
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE test_sets SET status = 'draft', drafted_by = :m WHERE test_set_id = :t",
                    {"m": model, "t": test_set_id})
            record_usage(conn, org_id, project_id, None, meter)
        set_job(org_id, job_id, "done")
    except Exception as e:
        traceback.print_exc()
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE test_sets SET status = 'failed', error = :e WHERE test_set_id = :t",
                    {"e": str(e)[:1000], "t": test_set_id})
            record_usage(conn, org_id, project_id, None, meter)
        set_job(org_id, job_id, "failed", str(e)[:1000])


# ---------------------------------------------------------------- runs

def select_cases(conn, test_set_id: str, subset: int | None) -> list[dict[str, Any]]:
    cases = rows(conn, """
        SELECT test_case_id, question, reference_answer, evidence, in_ci_subset, position FROM test_cases
        WHERE test_set_id = :t AND review_status = 'approved' ORDER BY position, created_at""", {"t": test_set_id})
    if subset and subset < len(cases):
        # The CI subset is fixed (flagged cases first), so every PR answers the same questions.
        cases = sorted(cases, key=lambda c: (not c["in_ci_subset"], c["position"]))[:subset]
    return cases


def start_run(org_id: str, run_id: str) -> None:
    try:
        _start_run(org_id, run_id)
    except Exception as e:  # noqa: BLE001 - a run that cannot start is failed, never left queued
        traceback.print_exc()
        finalize_run(org_id, run_id, error=f"The run could not start ({type(e).__name__}: {e})"[:1000])


def _start_run(org_id: str, run_id: str) -> None:
    with tenant_tx(org_id) as conn:
        run = one(conn, "SELECT * FROM runs WHERE run_id = :r", {"r": run_id})
        cases = select_cases(conn, str(run["test_set_id"]), run["subset"])
        batches = [(str(sid), [str(c["test_case_id"]) for c in cases[i : i + BATCH_SIZE]])
                   for sid in run["setup_ids"] for i in range(0, len(cases), BATCH_SIZE)]
        execute(conn, "UPDATE runs SET status = 'running', started_at = now(), jobs_total = :n WHERE run_id = :r",
                {"n": len(batches), "r": run_id})
    set_run_job(org_id, run_id, "running")
    if not batches:
        finalize_run(org_id, run_id, error="The test set has no approved questions.")
        return
    for setup_id, case_ids in batches:
        enqueue(EVAL, eval_batch, org_id, run_id, setup_id, case_ids, retries=0)


def eval_batch(org_id: str, run_id: str, setup_id: str, case_ids: list[str]) -> None:
    try:
        _eval_batch(org_id, run_id, setup_id, case_ids)
    except Exception as e:  # noqa: BLE001 - never leave a run hanging
        traceback.print_exc()
        with tenant_tx(org_id) as conn:
            execute(conn, "UPDATE runs SET error = coalesce(error || E'\\n', '') || :e WHERE run_id = :r",
                    {"e": f"batch failed ({type(e).__name__}: {e})"[:500], "r": run_id})
    _batch_done(org_id, run_id)


def _batch_done(org_id: str, run_id: str) -> None:
    with tenant_tx(org_id) as conn:
        r = one(conn, "UPDATE runs SET jobs_done = jobs_done + 1 WHERE run_id = :r RETURNING jobs_done, jobs_total",
                {"r": run_id})
    if r and r["jobs_done"] >= r["jobs_total"]:
        finalize_run(org_id, run_id)


def _eval_batch(org_id: str, run_id: str, setup_id: str, case_ids: list[str]) -> None:
    s = get_settings()
    with tenant_tx(org_id) as conn:
        run = one(conn, "SELECT * FROM runs WHERE run_id = :r", {"r": run_id})
        if run["status"] != "running":
            return
        if run["tokens_used"] >= run["token_budget"]:
            execute(conn, "UPDATE runs SET status = 'budget_exceeded' WHERE run_id = :r AND status = 'running'", {"r": run_id})
            return
        month = monthly_usage(conn, org_id)
        if month.exhausted:
            execute(conn, "UPDATE runs SET status = 'budget_exceeded', error = coalesce(error || E'\\n', '') || :e "
                          "WHERE run_id = :r AND status = 'running'", {"e": month.message(), "r": run_id})
            return
        snap = run["snapshot"]
        setup = snap["setups"][setup_id]
        cfg = setup["config"]
        ts = one(conn, "SELECT document_set_id FROM test_sets WHERE test_set_id = :t", {"t": run["test_set_id"]})
        cc = one(conn, "SELECT chunk_config_id FROM chunk_configs WHERE project_id = :p AND chunk_size = :s AND overlap = :o",
                 {"p": run["project_id"], "s": cfg["chunk_size"], "o": cfg.get("overlap", 0)})
        cases = rows(conn, "SELECT test_case_id, question, reference_answer, evidence FROM test_cases "
                           "WHERE test_case_id = ANY(CAST(:ids AS uuid[]))", {"ids": case_ids})
        done = {str(r["test_case_id"]) for r in rows(conn,
                "SELECT test_case_id FROM run_results WHERE run_id = :r AND setup_id = :s", {"r": run_id, "s": setup_id})}
    if not cc:
        raise RuntimeError(f"No index for chunk size {cfg['chunk_size']}; re-ingest the document set.")

    llm = llm_for_org(org_id)
    emb_model = cfg["embedding_model"]
    judge = make_judge(s.judge_backend, llm, snap.get("judge_model"), emb_model)
    batch_meter = UsageMeter()
    batch_cost = 0.0
    by_id = {str(c["test_case_id"]): c for c in cases}

    for cid in case_ids:
        if cid in done or cid not in by_id:
            continue
        case = by_id[cid]
        pipeline = UsageMeter()
        result: dict[str, Any] = {"answer": None, "contexts": [], "scores": {}, "error": None,
                                  "latency_ms": None, "retrieval_ms": None}
        judge_usage = UsageMeter()
        try:
            t0 = time.perf_counter()
            qvec = None
            if cfg["search_mode"] in ("vector", "hybrid"):
                vecs, u = llm.embed(emb_model, [case["question"]], kind="query")
                qvec = vecs[0]
                pipeline.add("embed", u)
            with tenant_tx(org_id) as conn:
                hits = retrieve(conn, document_set_id=str(ts["document_set_id"]), chunk_config_id=str(cc["chunk_config_id"]),
                                embedding_model=emb_model, query=case["question"], query_vec=qvec,
                                search_mode=cfg["search_mode"], top_k=int(cfg.get("top_k", 5)),
                                reranker=cfg.get("reranker"), rerank_candidates=int(cfg.get("rerank_candidates", 20)))
            t1 = time.perf_counter()
            text, u = answer_question(llm, cfg["answer_model"], case["question"], hits)
            pipeline.add("answer", u)
            t2 = time.perf_counter()
            contexts = [h.text for h in hits]
            flags = relevance_flags(case["evidence"], contexts)
            scores: dict[str, Any] = {
                "hit_rate": hit_rate(flags),
                "mrr": None if flags is None else round(mrr(flags), 4),
                "answer_f1": None if (f1 := answer_f1(text, case["reference_answer"])) is None else round(f1, 4),
            }
            if judge:
                jr = judge.score(case["question"], case["reference_answer"], text, contexts)
                scores.update(jr.scores)
                judge_usage = jr.usage
                if jr.errors:
                    scores["judge_errors"] = jr.errors
            result.update({
                "answer": text,
                "contexts": [{**h.as_dict(), "relevant": (flags[i] if flags else None)} for i, h in enumerate(hits)],
                "scores": scores,
                "retrieval_ms": int((t1 - t0) * 1000),
                "latency_ms": int((t2 - t0) * 1000),
            })
        except Exception as e:  # noqa: BLE001 - record and continue with the next question
            result["error"] = f"{type(e).__name__}: {e}"[:1000]
        for (k, m), u in pipeline.items.items():
            batch_meter.add(k, u)
        for (k, m), u in judge_usage.items.items():
            batch_meter.add(k, u)
        cost = pipeline.cost_usd
        jcost = judge_usage.cost_usd
        batch_cost += cost + jcost
        tokens_in = sum(u.tokens_in for u in pipeline.items.values())
        tokens_out = sum(u.tokens_out for u in pipeline.items.values())
        with tenant_tx(org_id) as conn:
            execute(conn, """
                INSERT INTO run_results (org_id, run_id, setup_id, test_case_id, answer, contexts, scores, latency_ms,
                                         retrieval_ms, tokens_in, tokens_out, judge_tokens, cost_usd, judge_cost_usd, error)
                VALUES (:o, :r, :s, :t, :a, CAST(:c AS jsonb), CAST(:sc AS jsonb), :l, :rl, :ti, :to, :jt, :cost, :jc, :err)
                ON CONFLICT (run_id, setup_id, test_case_id) DO NOTHING""",
                    {"o": org_id, "r": run_id, "s": setup_id, "t": cid, "a": result["answer"],
                     "c": _json(result["contexts"]), "sc": _json(result["scores"]), "l": result["latency_ms"],
                     "rl": result["retrieval_ms"], "ti": tokens_in, "to": tokens_out, "jt": judge_usage.tokens,
                     "cost": cost, "jc": jcost, "err": result["error"]})

    with tenant_tx(org_id) as conn:
        execute(conn, "UPDATE runs SET tokens_used = tokens_used + :t, cost_usd = cost_usd + :c WHERE run_id = :r",
                {"t": batch_meter.tokens, "c": batch_cost, "r": run_id})
        record_usage(conn, org_id, str(run["project_id"]), run_id, batch_meter)


def _json(v: Any) -> str:
    import json

    return json.dumps(v, default=str)


def finalize_run(org_id: str, run_id: str, error: str | None = None) -> None:
    s = get_settings()
    with tenant_tx(org_id) as conn:
        run = one(conn, "SELECT * FROM runs WHERE run_id = :r FOR UPDATE", {"r": run_id})
        if run["status"] in ("completed", "failed"):
            return
        results = rows(conn, "SELECT * FROM run_results WHERE run_id = :r", {"r": run_id})
        setups = {sid: {"name": v["name"], "config": v["config"]} for sid, v in run["snapshot"]["setups"].items()}
        summary = summarize(results, setups, s.usd_to_inr)
        summary["judge_model"] = run["snapshot"].get("judge_model")
        summary["n_questions"] = len({str(r["test_case_id"]) for r in results})
        if error:
            status = "failed"
        elif run["status"] == "budget_exceeded":
            status = "budget_exceeded"
        elif results and all(r["error"] for r in results):
            status, error = "failed", results[0]["error"]
        else:
            status = "completed"
        execute(conn, "UPDATE runs SET status = :s, summary = CAST(:sum AS jsonb), finished_at = :f, "
                      "error = coalesce(:e, error) WHERE run_id = :r",
                {"s": status, "sum": _json(summary), "f": datetime.now(timezone.utc), "e": error, "r": run_id})
        final_error = error or run["error"]
    # A run that answered everything is done; one that failed or stopped at a budget is reported as failed.
    if status == "completed":
        set_run_job(org_id, run_id, "done")
    else:
        reason = final_error or ("Stopped at the token budget." if status == "budget_exceeded" else "The run failed.")
        set_run_job(org_id, run_id, "failed", str(reason)[:1000])


def usage_cost(u: Usage) -> float:
    return u.cost_usd
