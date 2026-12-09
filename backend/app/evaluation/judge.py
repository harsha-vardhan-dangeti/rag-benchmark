"""LLM-as-judge metrics, following the RAGAS metric definitions.

  context_recall     share of reference-answer sentences that the retrieved contexts support
  context_precision  are the useful contexts ranked first? (mean precision@k over useful ranks)
  faithfulness       share of the answer's claims that the contexts support
  answer_relevancy   does the answer address the question? (mean cosine similarity between the
                     question and questions an LLM reverse-engineers from the answer; 0 if the
                     answer is noncommittal)

Two backends:
  builtin  the definitions above, implemented here with JSON-mode calls through the adapter.
           Metered exactly, and testable with a fake client. The default.
  ragas    the `ragas` library itself (`uv sync --extra ragas`, JUDGE_BACKEND=ragas).

The judge model is configured separately from the answer model, so a model never grades its
own answers. A judge failure on one question is stored as a missing score, not a failed run.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

from app.llm.adapter import LLMClient, Usage, UsageMeter

JUDGE_METRICS = ("context_recall", "context_precision", "faithfulness", "answer_relevancy")


@dataclass
class JudgeResult:
    scores: dict[str, float | None] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    usage: UsageMeter = field(default_factory=UsageMeter)


def _ctx_block(contexts: list[str]) -> str:
    return "\n\n".join(f"[{i}] {c}" for i, c in enumerate(contexts, start=1))


class BuiltinJudge:
    def __init__(self, llm: LLMClient, model: str, embedding_model: str):
        self.llm = llm
        self.model = model
        self.embedding_model = embedding_model

    def _ask(self, meter: UsageMeter, system: str, user: str) -> dict[str, Any]:
        data, usage = self.llm.chat_json(
            self.model,
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=1200,
        )
        meter.add("judge", usage)
        return data

    # -- metrics ----------------------------------------------------------
    def context_recall(self, meter: UsageMeter, question: str, reference: str, contexts: list[str]) -> float | None:
        data = self._ask(
            meter,
            "You check whether each sentence of a reference answer can be attributed to the given context. "
            'Reply as JSON: {"sentences": [{"sentence": str, "attributed": 0 or 1}]}.',
            f"Question: {question}\n\nContext:\n{_ctx_block(contexts)}\n\nReference answer: {reference}\n\n"
            "Split the reference answer into sentences. For each, set attributed to 1 only if the context "
            "contains the information in that sentence.",
        )
        verdicts = [int(s.get("attributed", 0)) for s in data.get("sentences", [])]
        return sum(verdicts) / len(verdicts) if verdicts else None

    def context_precision(self, meter: UsageMeter, question: str, reference: str, contexts: list[str]) -> float | None:
        if not contexts:
            return 0.0
        data = self._ask(
            meter,
            "You judge whether each context passage was useful for arriving at a given answer. "
            'Reply as JSON: {"verdicts": [0 or 1, ...]} with exactly one verdict per passage, in order.',
            f"Question: {question}\n\nAnswer: {reference}\n\nPassages:\n{_ctx_block(contexts)}",
        )
        v = [int(x) for x in data.get("verdicts", [])][: len(contexts)]
        if len(v) < len(contexts):
            v += [0] * (len(contexts) - len(v))
        if sum(v) == 0:
            return 0.0
        total, hits = 0.0, 0
        for k, useful in enumerate(v, start=1):
            if useful:
                hits += 1
                total += hits / k
        return total / sum(v)

    def faithfulness(self, meter: UsageMeter, question: str, answer: str, contexts: list[str]) -> float | None:
        data = self._ask(
            meter,
            "Break an answer into short standalone factual claims. Ignore statements that the information "
            'is unavailable. Reply as JSON: {"claims": [str]}.',
            f"Question: {question}\n\nAnswer: {answer}",
        )
        claims = [c for c in data.get("claims", []) if isinstance(c, str) and c.strip()]
        if not claims:
            return None  # e.g. "I don't know": nothing to verify
        data = self._ask(
            meter,
            "For each claim, decide whether it can be directly inferred from the context. "
            'Reply as JSON: {"verdicts": [{"claim": str, "supported": 0 or 1}]} in the same order.',
            f"Context:\n{_ctx_block(contexts)}\n\nClaims:\n" + "\n".join(f"- {c}" for c in claims),
        )
        v = [int(x.get("supported", 0)) for x in data.get("verdicts", [])][: len(claims)]
        return sum(v) / len(claims) if claims else None

    def answer_relevancy(self, meter: UsageMeter, question: str, answer: str) -> float | None:
        data = self._ask(
            meter,
            "Generate 3 questions that the given answer would be a good answer to, and say whether the "
            "answer is noncommittal (evasive, vague, or 'I don't know'). "
            'Reply as JSON: {"questions": [str, str, str], "noncommittal": 0 or 1}.',
            f"Answer: {answer}",
        )
        if int(data.get("noncommittal", 0)) == 1:
            return 0.0
        qs = [q for q in data.get("questions", []) if isinstance(q, str) and q.strip()]
        if not qs:
            return None
        vecs, usage = self.llm.embed(self.embedding_model, [question, *qs], kind="query")
        meter.add("judge", usage)
        q0 = vecs[0]
        sims = [_cos(q0, v) for v in vecs[1:]]
        return sum(sims) / len(sims)

    def score(self, question: str, reference: str, answer: str, contexts: list[str]) -> JudgeResult:
        res = JudgeResult()
        calls = {
            "context_recall": lambda: self.context_recall(res.usage, question, reference, contexts),
            "context_precision": lambda: self.context_precision(res.usage, question, reference, contexts),
            "faithfulness": lambda: self.faithfulness(res.usage, question, answer, contexts),
            "answer_relevancy": lambda: self.answer_relevancy(res.usage, question, answer),
        }
        for name, fn in calls.items():
            try:
                val = fn()
                res.scores[name] = None if val is None or math.isnan(val) else round(float(val), 4)
            except Exception as e:  # noqa: BLE001 - a judge failure is a missing score
                res.scores[name] = None
                res.errors[name] = f"{type(e).__name__}: {e}"[:300]
        return res


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class RagasJudge:
    """Delegates to the ragas library. Token usage is estimated from ragas' callbacks when available."""

    def __init__(self, llm: LLMClient, model: str, embedding_model: str):
        try:
            import ragas  # noqa: F401
        except ImportError as e:  # pragma: no cover - optional dependency
            raise RuntimeError("JUDGE_BACKEND=ragas needs `uv sync --extra ragas`") from e
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper

        self.model = model
        self.llm = LangchainLLMWrapper(ChatOpenAI(model=model.split(":", 1)[1], api_key=llm.openai_api_key, temperature=0))
        emb_name = embedding_model.split(":", 1)[1] if embedding_model.startswith("openai:") else "text-embedding-3-small"
        self.emb = LangchainEmbeddingsWrapper(OpenAIEmbeddings(model=emb_name, api_key=llm.openai_api_key))

    def score(self, question: str, reference: str, answer: str, contexts: list[str]) -> JudgeResult:
        from ragas import EvaluationDataset, evaluate
        from ragas.metrics import Faithfulness, LLMContextPrecisionWithReference, LLMContextRecall, ResponseRelevancy

        res = JudgeResult()
        ds = EvaluationDataset.from_list([
            {"user_input": question, "response": answer, "retrieved_contexts": contexts, "reference": reference}
        ])
        metrics = [LLMContextRecall(), LLMContextPrecisionWithReference(), Faithfulness(), ResponseRelevancy()]
        names = ["context_recall", "context_precision", "faithfulness", "answer_relevancy"]
        try:
            out = evaluate(ds, metrics=metrics, llm=self.llm, embeddings=self.emb, show_progress=False)
            row = out.to_pandas().iloc[0].to_dict()
            for name, m in zip(names, metrics):
                v = row.get(m.name)
                res.scores[name] = None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 4)
            try:
                tu = out.total_tokens()
                res.usage.add("judge", Usage(self.model, int(getattr(tu, "input_tokens", 0)), int(getattr(tu, "output_tokens", 0))))
            except Exception:  # noqa: BLE001 - token parsing is best effort
                pass
        except Exception as e:  # noqa: BLE001
            for n in names:
                res.scores[n] = None
                res.errors[n] = f"{type(e).__name__}: {e}"[:300]
        return res


def make_judge(backend: str, llm: LLMClient, model: str | None, embedding_model: str):
    if not model:
        return None
    if backend == "ragas":
        return RagasJudge(llm, model, embedding_model)
    return BuiltinJudge(llm, model, embedding_model)


def describe() -> str:
    return json.dumps({"metrics": JUDGE_METRICS})
