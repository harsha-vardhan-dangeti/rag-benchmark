"""The four retrieval designs from the brief, as setup presets."""

from __future__ import annotations

from typing import Any

from app.rag.retrieval import DEFAULT_RERANKER


def preset_setups(embedding_model: str, answer_model: str) -> list[dict[str, Any]]:
    base = {"embedding_model": embedding_model, "answer_model": answer_model, "top_k": 5}
    return [
        {"name": "A: Small chunks", "config": {**base, "chunk_size": 512, "overlap": 64, "search_mode": "vector", "reranker": None}},
        {"name": "B: Big chunks", "config": {**base, "chunk_size": 1024, "overlap": 128, "search_mode": "vector", "reranker": None}},
        {"name": "C: Hybrid search", "config": {**base, "chunk_size": 512, "overlap": 64, "search_mode": "hybrid", "reranker": None}},
        {"name": "D: Hybrid + rerank", "config": {**base, "chunk_size": 512, "overlap": 64, "search_mode": "hybrid",
                                                  "reranker": DEFAULT_RERANKER, "rerank_candidates": 20}},
    ]
