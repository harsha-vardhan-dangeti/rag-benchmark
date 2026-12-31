"""Two setups of one run, question by question (the scoreboard's Compare two setups view).

Every question both setups answered goes into one of four groups by whether each setup passed it. A question
passes when it has no error and its quality is at least PASS_MARK. A question with no quality (nothing could be
scored) counts as failed here, unlike the results drill-down's "failed only" filter, which leaves it out.
Quality per question is computed exactly as the scoreboard does, over the run's basis.
"""

from __future__ import annotations

from typing import Any

from app.evaluation.report import percentile, question_quality, quality_basis

PASS_MARK = 0.5
GROUPS: tuple[str, ...] = ("only_a", "only_b", "both_fail", "both_pass")


def evidence_rank(contexts: list[dict[str, Any]]) -> int | None:
    """1-based position of the first passage that contains the evidence quote, or None."""
    for i, c in enumerate(contexts or [], start=1):
        if c.get("relevant") is True:
            return i
    return None


def _side(r: dict[str, Any], basis: list[str]) -> dict[str, Any]:
    contexts = r.get("contexts") or []
    return {
        "answer": r.get("answer"),
        "contexts": contexts,
        "evidence_rank": evidence_rank(contexts),
        "quality": question_quality(r.get("scores") or {}, basis),
        "scores": r.get("scores") or {},
        "latency_ms": r.get("latency_ms"),
        "cost_usd": float(r.get("cost_usd") or 0),
        "error": r.get("error"),
    }


def _passed(side: dict[str, Any]) -> bool:
    return not side["error"] and side["quality"] is not None and side["quality"] >= PASS_MARK


def _stats(rs: list[dict[str, Any]], basis: list[str]) -> dict[str, Any]:
    """The scoreboard's formulas (see report.summarize), over the compared questions only."""
    means = []
    for m in basis:
        present = [r["scores"].get(m) for r in rs if (r.get("scores") or {}).get(m) is not None]
        if present:
            means.append(round(sum(present) / len(present), 4))
    p95 = percentile([r["latency_ms"] for r in rs if r.get("latency_ms") is not None], 95)
    return {
        "quality": round(sum(means) / len(means), 4) if means else None,
        "p95_latency_ms": round(p95) if p95 is not None else None,
        "cost_usd_per_q": round(sum(float(r.get("cost_usd") or 0) for r in rs) / len(rs), 6) if rs else None,
    }


def compare_setups(results: list[dict[str, Any]], a: str, b: str) -> dict[str, Any]:
    """Group the run's results for setups a and b. `results` are all of the run's result rows."""
    basis = quality_basis(results)
    by_a = {str(r["test_case_id"]): r for r in results if str(r["setup_id"]) == str(a)}
    by_b = {str(r["test_case_id"]): r for r in results if str(r["setup_id"]) == str(b)}
    shared = sorted(by_a.keys() & by_b.keys(), key=lambda q: by_a[q]["position"])

    groups: dict[str, list[dict[str, Any]]] = {g: [] for g in GROUPS}
    for q in shared:
        ra, rb = by_a[q], by_b[q]
        sa, sb = _side(ra, basis), _side(rb, basis)
        pa, pb = _passed(sa), _passed(sb)
        group = "both_pass" if pa and pb else "only_a" if pa else "only_b" if pb else "both_fail"
        groups[group].append({
            "test_case_id": ra["test_case_id"],
            "position": ra["position"],
            "question": ra["question"],
            "reference_answer": ra["reference_answer"],
            "evidence": ra.get("evidence"),
            "a": sa,
            "b": sb,
        })
    for items in groups.values():
        items.sort(key=lambda i: (-abs((i["a"]["quality"] or 0) - (i["b"]["quality"] or 0)), i["position"]))

    return {
        "compared": len(shared),
        "counts": {g: len(groups[g]) for g in GROUPS},
        "a": _stats([by_a[q] for q in shared], basis),
        "b": _stats([by_b[q] for q in shared], basis),
        "groups": groups,
    }
