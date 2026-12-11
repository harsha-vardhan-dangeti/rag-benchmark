"""Retrieval: vector search (pgvector), keyword search (Postgres full text), hybrid (RRF), rerank."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from sqlalchemy.engine import Connection

from app.config import get_settings
from app.db import rows, vec_literal
from app.llm.adapter import EMBEDDING_DIMS

RRF_K = 60


@dataclass
class Hit:
    chunk_id: str
    document_id: str
    text: str
    score: float
    title: str | None = None
    source_url: str | None = None
    filename: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "text": self.text,
            "score": round(float(self.score), 5),
            "title": self.title,
            "source_url": self.source_url,
            "filename": self.filename,
        }


_SELECT = """
  c.chunk_id::text AS chunk_id, c.document_id::text AS document_id, c.text,
  d.title, d.source_url, d.filename
"""


def vector_search(conn: Connection, *, document_set_id: str, chunk_config_id: str, embedding_model: str,
                  query_vec: list[float], limit: int) -> list[Hit]:
    dim = EMBEDDING_DIMS.get(embedding_model, len(query_vec))
    # The cast expression matches the partial HNSW index for this model.
    sql = f"""
      SELECT {_SELECT}, 1 - (c.embedding::vector({dim}) <=> CAST(:q AS vector({dim}))) AS score
      FROM chunks c JOIN documents d ON d.document_id = c.document_id
      WHERE c.document_set_id = :ds AND c.chunk_config_id = :cc AND c.embedding_model = :m
      ORDER BY c.embedding::vector({dim}) <=> CAST(:q AS vector({dim}))
      LIMIT :n
    """
    res = rows(conn, sql, {"q": vec_literal(query_vec), "ds": document_set_id, "cc": chunk_config_id,
                           "m": embedding_model, "n": limit})
    return [Hit(**r) for r in res]


_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]*")


def _tsquery(query: str) -> str:
    words = {w.lower().strip("-_") for w in _WORD.findall(query)}
    words = {w for w in words if len(w) > 1 and w.replace("-", "").replace("_", "").isalnum()}
    # OR the terms: AND-ing every word of a natural-language question matches almost nothing.
    return " | ".join(sorted(w.replace("-", " <-> ").replace("_", " <-> ") for w in words))


def keyword_search(conn: Connection, *, document_set_id: str, chunk_config_id: str, embedding_model: str,
                   query: str, limit: int) -> list[Hit]:
    tsq = _tsquery(query)
    if not tsq:
        return []
    sql = f"""
      SELECT {_SELECT}, ts_rank_cd(c.tsv, q, 32) AS score
      FROM chunks c JOIN documents d ON d.document_id = c.document_id,
           to_tsquery('english', :tsq) q
      WHERE c.document_set_id = :ds AND c.chunk_config_id = :cc AND c.embedding_model = :m AND c.tsv @@ q
      ORDER BY score DESC
      LIMIT :n
    """
    res = rows(conn, sql, {"tsq": tsq, "ds": document_set_id, "cc": chunk_config_id, "m": embedding_model, "n": limit})
    return [Hit(**r) for r in res]


def rrf_fuse(*lists: list[Hit], limit: int) -> list[Hit]:
    """Reciprocal rank fusion: score = sum over lists of 1 / (k + rank)."""
    scores: dict[str, float] = {}
    by_id: dict[str, Hit] = {}
    for hits in lists:
        for rank, h in enumerate(hits, start=1):
            scores[h.chunk_id] = scores.get(h.chunk_id, 0.0) + 1.0 / (RRF_K + rank)
            by_id.setdefault(h.chunk_id, h)
    ordered = sorted(scores, key=lambda cid: scores[cid], reverse=True)[:limit]
    out = []
    for cid in ordered:
        h = by_id[cid]
        out.append(Hit(h.chunk_id, h.document_id, h.text, scores[cid], h.title, h.source_url, h.filename))
    return out


# ---------------------------------------------------------------- reranker (FlashRank on CPU)

_rerank_lock = threading.Lock()
DEFAULT_RERANKER = "flashrank:ms-marco-MiniLM-L-12-v2"
# Rerank in groups of 5 passages: peak memory is about 1 GB lower than scoring 20 at once, at the same speed, so
# the worker fits on a 2 GB server. The default FlashRank model is int8-quantized, and its scores already shift
# slightly (up to about 0.02) with whichever passages share a batch, so grouping adds no new kind of error.
RERANK_GROUP = 5


@lru_cache
def _ranker(name: str):
    from flashrank import Ranker

    cache = get_settings().model_cache_dir / "flashrank"
    cache.mkdir(parents=True, exist_ok=True)
    return Ranker(model_name=name, cache_dir=str(cache), max_length=512)


def rerank(query: str, hits: list[Hit], top_k: int, model: str = DEFAULT_RERANKER) -> list[Hit]:
    if not hits:
        return []
    from flashrank import RerankRequest

    name = model.split(":", 1)[1] if ":" in model else model
    passages = [{"id": i, "text": h.text} for i, h in enumerate(hits)]
    ranked: list[dict] = []
    with _rerank_lock:
        for start in range(0, len(passages), RERANK_GROUP):
            group = passages[start : start + RERANK_GROUP]
            ranked.extend(_ranker(name).rerank(RerankRequest(query=query, passages=group)))
    ranked.sort(key=lambda r: float(r["score"]), reverse=True)
    out = []
    for r in ranked[:top_k]:
        h = hits[int(r["id"])]
        out.append(Hit(h.chunk_id, h.document_id, h.text, float(r["score"]), h.title, h.source_url, h.filename))
    return out


def retrieve(conn: Connection, *, document_set_id: str, chunk_config_id: str, embedding_model: str,
             query: str, query_vec: list[float] | None, search_mode: str, top_k: int,
             reranker: str | None = None, rerank_candidates: int = 20) -> list[Hit]:
    n = max(top_k, rerank_candidates if reranker else top_k)
    pool = max(n, top_k * 4) if search_mode == "hybrid" else n
    common = {"document_set_id": document_set_id, "chunk_config_id": chunk_config_id, "embedding_model": embedding_model}
    if search_mode == "vector":
        hits = vector_search(conn, query_vec=query_vec or [], limit=n, **common)
    elif search_mode == "keyword":
        hits = keyword_search(conn, query=query, limit=n, **common)
    elif search_mode == "hybrid":
        v = vector_search(conn, query_vec=query_vec or [], limit=pool, **common)
        k = keyword_search(conn, query=query, limit=pool, **common)
        hits = rrf_fuse(v, k, limit=n)
    else:
        raise ValueError(f"unknown search_mode {search_mode!r}")
    if reranker:
        return rerank(query, hits, top_k, reranker)
    return hits[:top_k]
