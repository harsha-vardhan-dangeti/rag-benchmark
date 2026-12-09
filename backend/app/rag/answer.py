"""Answer a question from retrieved passages."""

from __future__ import annotations

import re

from app.llm.adapter import LOCAL_ANSWER, LLMClient, Usage, split_model
from app.rag.retrieval import Hit

SYSTEM_PROMPT = (
    "You answer questions about a set of documents. Use only the numbered context passages. "
    "If the passages do not contain the answer, say \"I don't know based on the provided documents.\" "
    "Be concise: one to four sentences. Do not mention the passages or their numbers."
)

STOPWORDS = set(
    """a an the is are was were be been being of to in on for and or but if then else with without by at from as
    that this these those it its into about over under what which who whom whose when where why how do does did
    can could should would may might must will shall i you he she we they them their our your my me us not no yes
    there here than so such any all each every some more most other only own same too very just also use used""".split()
)


def build_prompt(question: str, hits: list[Hit]) -> list[dict[str, str]]:
    ctx = "\n\n".join(f"[{i}] {h.text}" for i, h in enumerate(hits, start=1))
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Context passages:\n\n{ctx}\n\nQuestion: {question}"},
    ]


def answer(llm: LLMClient, model: str, question: str, hits: list[Hit]) -> tuple[str, Usage]:
    provider, _ = split_model(model)
    if model == LOCAL_ANSWER or provider == "local":
        return extractive_answer(question, hits), Usage(model)
    return llm.chat(model, build_prompt(question, hits), max_tokens=400)


def content_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS and len(w) > 1]


_SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def extractive_answer(question: str, hits: list[Hit], max_sentences: int = 2) -> str:
    """Offline answerer: returns the context sentences that best overlap the question.

    Not a substitute for an LLM. It exists so the whole pipeline runs without a key, and so
    retrieval quality can be compared on its own."""
    q = set(content_words(question))
    if not q or not hits:
        return "I don't know based on the provided documents."
    scored: list[tuple[float, int, str]] = []
    for rank, h in enumerate(hits):
        for s in _SENT.split(h.text):
            s = s.strip().lstrip("#*- ").strip()
            words = content_words(s)
            if len(words) < 4 or s.startswith("```"):
                continue
            overlap = len(q & set(words))
            if overlap == 0:
                continue
            score = overlap / (len(q) ** 0.5 * len(set(words)) ** 0.25) - 0.05 * rank
            scored.append((score, rank, s))
    if not scored:
        return "I don't know based on the provided documents."
    scored.sort(key=lambda t: -t[0])
    picked: list[str] = []
    for _, _, s in scored:
        if s not in picked:
            picked.append(s)
        if len(picked) >= max_sentences:
            break
    return " ".join(picked)
