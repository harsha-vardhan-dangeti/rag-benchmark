"""The CI quality gate.

A run passes when, for every setup in it:
  * every metric with a floor is at or above that floor, and
  * no metric is more than `max_drop` (default 0.05) below the project's baseline for that setup.

The baseline is compared on the same questions the run answered (CI runs a 20-question
subset), so a subset run is not judged against a full-exam average.
"""

from __future__ import annotations

from typing import Any

from app.evaluation.report import ALL_METRICS, METRIC_LABELS, question_quality


def _means(results: list[dict[str, Any]], metrics: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for m in metrics:
        vals = [r["scores"].get(m) for r in results if r["scores"].get(m) is not None]
        if vals:
            out[m] = sum(vals) / len(vals)
    return out


def evaluate_gate(
    *,
    run_results: list[dict[str, Any]],
    setup_names: dict[str, str],
    baselines: dict[str, list[dict[str, Any]]],
    gate_config: dict[str, Any],
    basis: list[str],
    questions: dict[str, str],
) -> dict[str, Any]:
    floors: dict[str, float] = gate_config.get("floors", {}) or {}
    max_drop = float(gate_config.get("max_drop", 0.05))
    checks: list[dict[str, Any]] = []
    reasons: list[str] = []

    by_setup: dict[str, list[dict[str, Any]]] = {}
    for r in run_results:
        by_setup.setdefault(str(r["setup_id"]), []).append(r)

    for sid, rs in by_setup.items():
        name = setup_names.get(sid, sid)
        metrics = [m for m in ALL_METRICS if m in floors or m in basis]
        cur = _means(rs, metrics)
        for m, floor in floors.items():
            if m not in cur:
                continue
            ok = cur[m] >= float(floor)
            checks.append({"setup_id": sid, "setup": name, "kind": "floor", "metric": m, "value": round(cur[m], 4),
                           "threshold": float(floor), "passed": ok})
            if not ok:
                reasons.append(f"{name}: {METRIC_LABELS.get(m, m)} {cur[m]:.3f} is below the floor {float(floor):.3f}")

        base_rows = baselines.get(sid)
        if base_rows:
            asked = {str(r["test_case_id"]) for r in rs}
            same_q = [b for b in base_rows if str(b["test_case_id"]) in asked]
            base = _means(same_q or base_rows, metrics)
            for m, v in cur.items():
                if m not in base:
                    continue
                drop = base[m] - v
                ok = drop <= max_drop + 1e-9
                checks.append({"setup_id": sid, "setup": name, "kind": "baseline", "metric": m, "value": round(v, 4),
                               "baseline": round(base[m], 4), "drop": round(drop, 4), "threshold": max_drop,
                               "passed": ok, "compared_on": len(same_q) or len(base_rows)})
                if not ok:
                    reasons.append(
                        f"{name}: {METRIC_LABELS.get(m, m)} fell {drop:.3f} below the baseline "
                        f"({v:.3f} vs {base[m]:.3f}; allowed drop {max_drop:.2f})"
                    )
        else:
            checks.append({"setup_id": sid, "setup": name, "kind": "baseline", "metric": None, "passed": True,
                           "note": "no baseline set for this setup; only floors were checked"})

    worst = []
    for r in run_results:
        q = question_quality(r["scores"], basis)
        if q is not None:
            worst.append({
                "setup": setup_names.get(str(r["setup_id"]), str(r["setup_id"])),
                "test_case_id": str(r["test_case_id"]),
                "question": questions.get(str(r["test_case_id"]), ""),
                "quality": round(q, 3),
                "answer": (r.get("answer") or "")[:300],
            })
    worst.sort(key=lambda w: w["quality"])
    return {"passed": not reasons, "reasons": reasons, "checks": checks, "worst_questions": worst[:5]}
