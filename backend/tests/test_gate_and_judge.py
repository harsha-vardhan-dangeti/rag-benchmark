import json

from app.evaluation.gate import evaluate_gate
from app.evaluation.judge import BuiltinJudge
from app.llm.adapter import Usage


def _res(setup, q, hr, m):
    return {"setup_id": setup, "test_case_id": q, "scores": {"hit_rate": hr, "mrr": m}, "answer": "a"}


def test_gate_floors_and_baseline_drop():
    cfg = {"floors": {"hit_rate": 0.5}, "max_drop": 0.05}
    current = [_res("s", f"q{i}", 1.0 if i < 7 else 0.0, 1.0 if i < 7 else 0.0) for i in range(10)]  # 0.7
    base = [_res("s", f"q{i}", 1.0 if i < 8 else 0.0, 1.0 if i < 8 else 0.0) for i in range(10)]  # 0.8
    out = evaluate_gate(run_results=current, setup_names={"s": "A"}, baselines={"s": base}, gate_config=cfg,
                        basis=["hit_rate", "mrr"], questions={})
    assert not out["passed"]
    assert any("fell 0.100 below the baseline" in r for r in out["reasons"])
    assert out["worst_questions"][0]["quality"] == 0.0

    # Within the allowed drop: passes.
    base_ok = [_res("s", f"q{i}", 1.0 if i < 7 else 0.0, 1.0 if i < 7 else 0.0) for i in range(10)]
    ok = evaluate_gate(run_results=current, setup_names={"s": "A"}, baselines={"s": base_ok}, gate_config=cfg,
                       basis=["hit_rate", "mrr"], questions={})
    assert ok["passed"], ok["reasons"]


def test_gate_compares_baseline_on_the_same_questions():
    """A 2-question CI run is compared with the baseline's scores on those 2 questions only."""
    current = [_res("s", "q0", 1.0, 1.0), _res("s", "q1", 1.0, 1.0)]
    base = [_res("s", "q0", 1.0, 1.0), _res("s", "q1", 1.0, 1.0)] + [_res("s", f"x{i}", 0.0, 0.0) for i in range(8)]
    out = evaluate_gate(run_results=current, setup_names={"s": "A"}, baselines={"s": base},
                        gate_config={"floors": {}, "max_drop": 0.05}, basis=["hit_rate"], questions={})
    check = next(c for c in out["checks"] if c["kind"] == "baseline" and c["metric"] == "hit_rate")
    assert check["baseline"] == 1.0 and check["compared_on"] == 2


def test_gate_floor_failure():
    current = [_res("s", "q0", 0.0, 0.0)]
    out = evaluate_gate(run_results=current, setup_names={"s": "A"}, baselines={}, gate_config={"floors": {"mrr": 0.4}},
                        basis=["hit_rate", "mrr"], questions={"q0": "why?"})
    assert not out["passed"] and "below the floor" in out["reasons"][0]
    assert out["worst_questions"][0]["question"] == "why?"


class FakeLLM:
    """Answers judge prompts with canned JSON, keyed on words in the system prompt."""

    def __init__(self):
        self.calls = 0

    def chat_json(self, model, messages, **kw):
        self.calls += 1
        system = messages[0]["content"]
        if "attributed" in system:
            data = {"sentences": [{"sentence": "a", "attributed": 1}, {"sentence": "b", "attributed": 0}]}
        elif "useful" in system:
            data = {"verdicts": [0, 1, 1]}
        elif "standalone factual claims" in system:
            data = {"claims": ["c1", "c2", "c3"]}
        elif "directly inferred" in system:
            data = {"verdicts": [{"supported": 1}, {"supported": 1}, {"supported": 0}]}
        else:
            data = {"questions": ["q", "q", "q"], "noncommittal": 0}
        return data, Usage(model, 100, 20)

    def embed(self, model, texts, kind="passage"):
        return [[1.0, 0.0] for _ in texts], Usage(model, 10, 0)


def test_builtin_judge_follows_ragas_definitions():
    j = BuiltinJudge(FakeLLM(), "openai:gpt-4o", "openai:text-embedding-3-small")
    r = j.score("question", "reference", "answer", ["c1", "c2", "c3"])
    assert r.scores["context_recall"] == 0.5
    # Useful at ranks 2 and 3: (1/2 + 2/3) / 2
    assert abs(r.scores["context_precision"] - round((0.5 + 2 / 3) / 2, 4)) < 1e-4
    assert abs(r.scores["faithfulness"] - round(2 / 3, 4)) < 1e-4
    assert r.scores["answer_relevancy"] == 1.0
    assert r.usage.tokens > 0 and not r.errors


def test_judge_failure_is_a_missing_score():
    class Broken(FakeLLM):
        def chat_json(self, model, messages, **kw):
            raise RuntimeError("judge down")

    r = BuiltinJudge(Broken(), "openai:gpt-4o", "local:x").score("q", "r", "a", ["c"])
    assert all(v is None for v in r.scores.values())
    assert "judge down" in json.dumps(r.errors)
