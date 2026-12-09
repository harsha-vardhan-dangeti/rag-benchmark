"""Turn per-question results into a ranked scoreboard with claims backed by example questions."""

from __future__ import annotations

import math
from typing import Any

from app.evaluation.judge import JUDGE_METRICS

RETRIEVAL_METRICS = ("hit_rate", "mrr")
ALL_METRICS = (*JUDGE_METRICS, *RETRIEVAL_METRICS, "answer_f1")
METRIC_LABELS = {
    "context_recall": "Context recall",
    "context_precision": "Context precision",
    "faithfulness": "Faithfulness",
    "answer_relevancy": "Answer relevancy",
    "hit_rate": "Hit rate",
    "mrr": "MRR",
    "answer_f1": "Answer F1",
}
# When two setups score within this much quality, prefer the faster / cheaper one.
TIE_TOLERANCE = 0.01


def percentile(values: list[float], p: float) -> float | None:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    k = (len(vals) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def quality_basis(results: list[dict[str, Any]]) -> list[str]:
    """Judge metrics when the run had a judge, otherwise retrieval metrics only."""
    judged = any(
        r["scores"].get(m) is not None for r in results for m in JUDGE_METRICS
    )
    return list(JUDGE_METRICS) if judged else list(RETRIEVAL_METRICS)


def question_quality(scores: dict[str, Any], basis: list[str]) -> float | None:
    vals = [scores.get(m) for m in basis if scores.get(m) is not None]
    return sum(vals) / len(vals) if vals else None


def summarize(results: list[dict[str, Any]], setups: dict[str, dict[str, Any]], usd_to_inr: float) -> dict[str, Any]:
    basis = quality_basis(results)
    by_setup: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        by_setup.setdefault(str(r["setup_id"]), []).append(r)

    rows: list[dict[str, Any]] = []
    for sid, setup in setups.items():
        rs = by_setup.get(sid, [])
        metrics: dict[str, Any] = {}
        for m in ALL_METRICS:
            vals = [r["scores"].get(m) for r in rs]
            present = [v for v in vals if v is not None]
            if present:
                metrics[m] = {"mean": round(sum(present) / len(present), 4), "n": len(present), "missing": len(vals) - len(present)}
        means = [metrics[m]["mean"] for m in basis if m in metrics]
        n = len(rs)
        lat = [r["latency_ms"] for r in rs if r.get("latency_ms") is not None]
        ret = [r["retrieval_ms"] for r in rs if r.get("retrieval_ms") is not None]
        cost = sum(float(r.get("cost_usd") or 0) for r in rs)
        tokens = sum(int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0) + int(r.get("judge_tokens") or 0) for r in rs)
        rows.append({
            "setup_id": sid,
            "name": setup["name"],
            "config": setup["config"],
            "n": n,
            "n_errors": sum(1 for r in rs if r.get("error")),
            "metrics": metrics,
            "quality": round(sum(means) / len(means), 4) if means else None,
            "latency_p50_ms": _round(percentile(lat, 50)),
            "latency_p95_ms": _round(percentile(lat, 95)),
            "retrieval_p95_ms": _round(percentile(ret, 95)),
            "cost_per_question_usd": round(cost / n, 6) if n else None,
            "cost_per_question_inr": round(cost / n * usd_to_inr, 4) if n else None,
            "tokens_per_question": round(tokens / n) if n else None,
        })

    def sort_key(r: dict[str, Any]):
        return (-(r["quality"] if r["quality"] is not None else -1), r["latency_p95_ms"] or 0, r["cost_per_question_usd"] or 0)

    rows.sort(key=sort_key)
    for i, r in enumerate(rows, start=1):
        r["rank"] = i

    recommended, reason = _recommend(rows)
    return {
        "quality_basis": basis,
        "setups": rows,
        "recommended_setup_id": recommended["setup_id"] if recommended else None,
        "recommendation": reason,
        "insights": _insights(rows, by_setup, basis, recommended),
    }


def _round(v: float | None) -> int | None:
    return None if v is None else int(round(v))


def _recommend(rows: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    scored = [r for r in rows if r["quality"] is not None]
    if not scored:
        return None, "No scores yet."
    best = scored[0]
    # Prefer a cheaper or faster setup when quality is effectively tied.
    tied = [r for r in scored if best["quality"] - r["quality"] <= TIE_TOLERANCE]
    pick = min(tied, key=lambda r: ((r["cost_per_question_usd"] or 0), (r["latency_p95_ms"] or 0)))
    if pick is best:
        return best, f"{best['name']} has the highest quality ({best['quality']:.3f})."
    return pick, (
        f"{pick['name']} is within {TIE_TOLERANCE} of the top quality ({pick['quality']:.3f} vs "
        f"{best['quality']:.3f} for {best['name']}) and is cheaper or faster, so it is the better default."
    )


def _fmt_latency_delta(ms: float) -> str:
    return f"{abs(ms) / 1000:.2f} s" if abs(ms) >= 1000 else f"{abs(ms):.0f} ms"


def _insights(rows, by_setup, basis, recommended) -> list[dict[str, Any]]:
    if not recommended:
        return []
    w = recommended
    wq = {str(r["test_case_id"]): r for r in by_setup.get(w["setup_id"], [])}
    out = []
    for o in rows:
        if o["setup_id"] == w["setup_id"] or o["quality"] is None or w["quality"] is None:
            continue
        rel = (w["quality"] - o["quality"]) / o["quality"] * 100 if o["quality"] else None
        lat_d = (w["latency_p95_ms"] or 0) - (o["latency_p95_ms"] or 0)
        cost_d = (w["cost_per_question_inr"] or 0) - (o["cost_per_question_inr"] or 0)
        parts = []
        if rel is not None:
            parts.append(
                f"{w['name']} scores {abs(rel):.0f}% {'higher' if rel >= 0 else 'lower'} than {o['name']} "
                f"({w['quality']:.3f} vs {o['quality']:.3f})"
            )
        tail = []
        if abs(lat_d) >= 1:
            tail.append(f"is {_fmt_latency_delta(lat_d)} {'slower' if lat_d > 0 else 'faster'} at p95")
        if abs(cost_d) >= 0.0001:
            tail.append(f"costs ₹{abs(cost_d):.4f} {'more' if cost_d > 0 else 'less'} per question")
        sentence = parts[0] if parts else ""
        if tail:
            sentence += (", but " if (lat_d > 0 or cost_d > 0) else ", and ") + " and ".join(tail)
        metric_deltas = []
        for m in basis:
            if m in w["metrics"] and m in o["metrics"]:
                metric_deltas.append({"metric": m, "from": o["metrics"][m]["mean"], "to": w["metrics"][m]["mean"]})
        # Back the claim with the questions where the two setups differ most.
        oq = {str(r["test_case_id"]): r for r in by_setup.get(o["setup_id"], [])}
        diffs = []
        for tc, wr in wq.items():
            orr = oq.get(tc)
            if not orr:
                continue
            a, b = question_quality(wr["scores"], basis), question_quality(orr["scores"], basis)
            if a is None or b is None:
                continue
            diffs.append((a - b, tc, a, b))
        diffs.sort(key=lambda t: -t[0])
        wins = [{"test_case_id": tc, "winner": round(a, 3), "other": round(b, 3)} for d, tc, a, b in diffs if d > 0][:3]
        losses = [{"test_case_id": tc, "winner": round(a, 3), "other": round(b, 3)} for d, tc, a, b in reversed(diffs) if d < 0][:3]
        out.append({
            "vs_setup_id": o["setup_id"],
            "text": sentence + ".",
            "quality_delta_pct": None if rel is None else round(rel, 1),
            "latency_p95_delta_ms": round(lat_d),
            "cost_delta_inr": round(cost_d, 4),
            "metric_deltas": metric_deltas,
            "examples_better": wins,
            "examples_worse": losses,
        })
    return out
