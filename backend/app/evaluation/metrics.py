"""Metrics that need no LLM.

Each test case carries an evidence quote from its source document. A retrieved chunk counts
as relevant when it contains that quote (allowing for a chunk boundary cutting it), which
gives exact, repeatable retrieval scores:

  hit_rate   did search find the right passage anywhere in the top k?
  mrr        how near the top was it? (1 / rank of the first relevant chunk)
  answer_f1  token overlap between the answer and the reference answer (SQuAD-style F1)
"""

from __future__ import annotations

import re
import string
from collections import Counter
from difflib import SequenceMatcher

_PUNCT = str.maketrans({c: " " for c in string.punctuation})


def norm_tokens(text: str) -> list[str]:
    return text.lower().translate(_PUNCT).split()


def evidence_in_chunk(evidence: str, chunk_text: str) -> bool:
    ev = norm_tokens(evidence)
    if not ev:
        return False
    ch = norm_tokens(chunk_text)
    if not ch:
        return False
    if " ".join(ev) in " ".join(ch):
        return True
    # The quote may be cut by a chunk boundary: accept a long contiguous run of it.
    m = SequenceMatcher(None, ev, ch, autojunk=False).find_longest_match(0, len(ev), 0, len(ch))
    need = len(ev) if len(ev) <= 5 else max(5, int(0.6 * len(ev) + 0.5))
    return m.size >= need


def relevance_flags(evidence: str | None, contexts: list[str]) -> list[bool] | None:
    if not evidence:
        return None
    return [evidence_in_chunk(evidence, c) for c in contexts]


def hit_rate(flags: list[bool] | None) -> float | None:
    if flags is None:
        return None
    return 1.0 if any(flags) else 0.0


def mrr(flags: list[bool] | None) -> float | None:
    if flags is None:
        return None
    for i, f in enumerate(flags, start=1):
        if f:
            return 1.0 / i
    return 0.0


_ARTICLES = re.compile(r"\b(a|an|the)\b")


def answer_f1(answer: str | None, reference: str | None) -> float | None:
    if not answer or not reference:
        return None
    a = _ARTICLES.sub(" ", answer.lower()).translate(_PUNCT).split()
    r = _ARTICLES.sub(" ", reference.lower()).translate(_PUNCT).split()
    if not a or not r:
        return 0.0
    common = Counter(a) & Counter(r)
    same = sum(common.values())
    if same == 0:
        return 0.0
    p, rc = same / len(a), same / len(r)
    return 2 * p * rc / (p + rc)
