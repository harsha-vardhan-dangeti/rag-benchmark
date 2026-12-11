"""One adapter for every model call: embeddings, answers and judge calls.

Model names are "provider:name" strings, so switching or adding providers is a config change:
    openai:text-embedding-3-small   openai:gpt-4o-mini   openai:gpt-4o
    local:BAAI/bge-small-en-v1.5    local:extractive

With no OpenAI key the system runs fully offline on the local models. Local models cost 0.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from app.config import get_settings

# USD per 1M tokens: (input, output). Embedding models only have input.
PRICES: dict[str, tuple[float, float]] = {
    "openai:text-embedding-3-small": (0.02, 0.0),
    "openai:text-embedding-3-large": (0.13, 0.0),
    "openai:gpt-4o-mini": (0.15, 0.60),
    "openai:gpt-4o": (2.50, 10.00),
    "openai:gpt-4.1-mini": (0.40, 1.60),
    "openai:gpt-4.1-nano": (0.10, 0.40),
    "openai:gpt-4.1": (2.00, 8.00),
}

EMBEDDING_DIMS: dict[str, int] = {
    "openai:text-embedding-3-small": 1536,
    "openai:text-embedding-3-large": 3072,
    "local:BAAI/bge-small-en-v1.5": 384,
}

LOCAL_EMBEDDING = "local:BAAI/bge-small-en-v1.5"
# Local models embed 16 texts at a time: peak memory stays near 0.7 GB instead of about 1.9 GB at 128, with no
# loss of speed, so the worker fits on a 2 GB server.
LOCAL_EMBED_BATCH = 16
LOCAL_ANSWER = "local:extractive"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@dataclass
class Usage:
    model: str
    tokens_in: int = 0
    tokens_out: int = 0

    @property
    def tokens(self) -> int:
        return self.tokens_in + self.tokens_out

    @property
    def cost_usd(self) -> float:
        p_in, p_out = PRICES.get(self.model, (0.0, 0.0))
        return (self.tokens_in * p_in + self.tokens_out * p_out) / 1_000_000


@dataclass
class UsageMeter:
    """Accumulates usage per (kind, model) for metering into usage_events."""

    items: dict[tuple[str, str], Usage] = field(default_factory=dict)

    def add(self, kind: str, usage: Usage) -> None:
        cur = self.items.setdefault((kind, usage.model), Usage(usage.model))
        cur.tokens_in += usage.tokens_in
        cur.tokens_out += usage.tokens_out

    @property
    def tokens(self) -> int:
        return sum(u.tokens for u in self.items.values())

    @property
    def cost_usd(self) -> float:
        return sum(u.cost_usd for u in self.items.values())


class LLMError(RuntimeError):
    pass


def split_model(model: str) -> tuple[str, str]:
    if ":" not in model:
        return "openai", model
    provider, name = model.split(":", 1)
    return provider, name


# ---------------------------------------------------------------- tokens

@lru_cache
def _encoding():
    import tiktoken

    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(get_settings().model_cache_dir / "tiktoken"))
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_encoding().encode(text, disallowed_special=()))


def encode(text: str) -> list[int]:
    return _encoding().encode(text, disallowed_special=())


def decode(tokens: list[int]) -> str:
    return _encoding().decode(tokens)


# ---------------------------------------------------------------- local models

_local_lock = threading.Lock()


def public_model_downloads() -> None:
    """Local models are public; don't send an HF_TOKEN (an expired one turns downloads into 401s)."""
    os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")


@lru_cache
def _local_embedder(name: str):
    public_model_downloads()
    from fastembed import TextEmbedding

    cache = get_settings().model_cache_dir / "fastembed"
    cache.mkdir(parents=True, exist_ok=True)
    return TextEmbedding(model_name=name, cache_dir=str(cache))


# ---------------------------------------------------------------- client

class LLMClient:
    """Calls models for one org. Pass the org's own key (bring-your-own-key) if it has one."""

    def __init__(self, openai_api_key: str | None = None):
        s = get_settings()
        self.openai_api_key = openai_api_key or s.openai_api_key or None
        self._openai = None

    @property
    def has_openai(self) -> bool:
        return bool(self.openai_api_key)

    def _client(self):
        if not self.openai_api_key:
            raise LLMError("No OpenAI API key is configured. Add one in Settings or set OPENAI_API_KEY.")
        if self._openai is None:
            from openai import OpenAI

            kwargs: dict[str, Any] = {"api_key": self.openai_api_key, "max_retries": 4, "timeout": 120}
            if get_settings().openai_base_url:
                kwargs["base_url"] = get_settings().openai_base_url
            self._openai = OpenAI(**kwargs)
        return self._openai

    # -- defaults ---------------------------------------------------------
    def default_embedding_model(self) -> str:
        s = get_settings()
        return s.default_embedding_model or ("openai:text-embedding-3-small" if self.has_openai else LOCAL_EMBEDDING)

    def default_answer_model(self) -> str:
        s = get_settings()
        return s.default_answer_model or ("openai:gpt-4o-mini" if self.has_openai else LOCAL_ANSWER)

    def default_judge_model(self) -> str | None:
        s = get_settings()
        if s.default_judge_model:
            return s.default_judge_model
        return "openai:gpt-4o" if self.has_openai else None

    # -- embeddings -------------------------------------------------------
    def embed(self, model: str, texts: list[str], *, kind: str = "passage", batch: int = 128) -> tuple[list[list[float]], Usage]:
        provider, name = split_model(model)
        usage = Usage(model)
        out: list[list[float]] = []
        if provider == "local":
            if kind == "query" and "bge" in name.lower():
                texts = [BGE_QUERY_PREFIX + t for t in texts]
            step = min(batch, LOCAL_EMBED_BATCH)
            with _local_lock:
                emb = _local_embedder(name)
                for i in range(0, len(texts), step):
                    out.extend(v.tolist() for v in emb.embed(texts[i : i + step], batch_size=step))
            return out, usage
        if provider == "openai":
            client = self._client()
            for i in range(0, len(texts), batch):
                part = [t if t.strip() else " " for t in texts[i : i + batch]]
                resp = client.embeddings.create(model=name, input=part)
                out.extend(d.embedding for d in sorted(resp.data, key=lambda d: d.index))
                usage.tokens_in += resp.usage.prompt_tokens
            return out, usage
        raise LLMError(f"Unknown embedding provider in {model!r}")

    # -- chat -------------------------------------------------------------
    def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 800,
    ) -> tuple[str, Usage]:
        provider, name = split_model(model)
        if provider != "openai":
            raise LLMError(f"{model!r} is not a chat model")
        kwargs: dict[str, Any] = {"model": name, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = self._client().chat.completions.create(**kwargs)
        usage = Usage(model, resp.usage.prompt_tokens, resp.usage.completion_tokens)
        return resp.choices[0].message.content or "", usage

    def chat_json(self, model: str, messages: list[dict[str, str]], **kw: Any) -> tuple[dict[str, Any], Usage]:
        text, usage = self.chat(model, messages, json_mode=True, **kw)
        return parse_json(text), usage


def parse_json(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise LLMError(f"Model did not return JSON: {text[:200]}")
