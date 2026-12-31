"""Grouping two setups' results from one run by pass/fail (the Compare two setups view)."""

from app.evaluation.compare import compare_setups, evidence_rank


def _res(setup, q, pos, hr, mrr, contexts=None, error=None, latency=10, cost=0.0):
    return {
        "setup_id": setup,
        "test_case_id": q,
        "position": pos,
        "question": f"question {q}",
        "reference_answer": f"reference {q}",
        "evidence": f"evidence {q}",
        "answer": f"answer {setup} {q}",
        "contexts": contexts if contexts is not None else [],
        "scores": {"hit_rate": hr, "mrr": mrr},
        "latency_ms": latency,
        "cost_usd": cost,
        "error": error,
    }


def test_groups_by_pass_mark():
    rs = [_res("A", "q1", 1, 1, 1), _res("B", "q1", 1, 0, 0),      # only_a
          _res("A", "q2", 2, 0, 0), _res("B", "q2", 2, 1, 1),      # only_b
          _res("A", "q3", 3, 0, 0), _res("B", "q3", 3, 0, 0),      # both_fail
          _res("A", "q4", 4, 1, 0.5), _res("B", "q4", 4, 1, 1)]    # both_pass (0.75 vs 1.0)
    out = compare_setups(rs, "A", "B")
    assert out["counts"] == {"only_a": 1, "only_b": 1, "both_fail": 1, "both_pass": 1}
    assert [i["test_case_id"] for i in out["groups"]["only_b"]] == ["q2"]


def test_exactly_half_passes_and_error_fails():
    rs = [_res("A", "q1", 1, 1, 0), _res("B", "q1", 1, 1, 0, error="timeout")]
    assert compare_setups(rs, "A", "B")["counts"]["only_a"] == 1   # 0.5 passes; error fails


def test_missing_scores_count_as_failed():
    rs = [_res("A", "q1", 1, None, None), _res("B", "q1", 1, 1, 1)]
    assert compare_setups(rs, "A", "B")["counts"]["only_b"] == 1


def test_only_shared_questions_are_compared():
    rs = [_res("A", "q1", 1, 1, 1), _res("B", "q1", 1, 1, 1), _res("A", "q2", 2, 1, 1)]
    out = compare_setups(rs, "A", "B")
    assert out["compared"] == 1 and sum(out["counts"].values()) == 1


def test_sorted_by_quality_gap_then_position():
    rs = [_res("A", "q1", 1, 1, 0.6), _res("B", "q1", 1, 0, 0),   # gap 0.8
          _res("A", "q2", 2, 1, 1), _res("B", "q2", 2, 0, 0),     # gap 1.0
          _res("A", "q3", 3, 1, 1), _res("B", "q3", 3, 0, 0)]     # gap 1.0
    assert [i["test_case_id"] for i in compare_setups(rs, "A", "B")["groups"]["only_a"]] == ["q2", "q3", "q1"]


def test_evidence_rank():
    assert evidence_rank([{"relevant": False}, {"relevant": True}, {"relevant": True}]) == 2
    assert evidence_rank([{"relevant": False}]) is None
    assert evidence_rank([{"relevant": None}, {"relevant": None}]) is None   # no evidence quote


def test_stats_cover_compared_questions_only():
    rs = [_res("A", "q1", 1, 1, 1, latency=100, cost=0.002), _res("B", "q1", 1, 0, 0, latency=300),
          _res("A", "q2", 2, 0, 0, latency=999)]   # q2 not shared: excluded
    out = compare_setups(rs, "A", "B")
    assert out["a"] == {"quality": 1.0, "p95_latency_ms": 100, "cost_usd_per_q": 0.002}
    assert out["b"]["quality"] == 0.0
