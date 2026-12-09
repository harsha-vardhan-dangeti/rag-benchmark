"""Token-based chunking that respects paragraphs, headings and tables.

Blocks (paragraphs, code blocks, table rows) are packed greedily into chunks of at most
chunk_size tokens. A block larger than a chunk is split by sentence, and a table larger than
a chunk is split by rows, each part keeping the table header. Consecutive chunks share up
to `overlap` tokens of trailing blocks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.llm.adapter import count_tokens, decode, encode


@dataclass
class Chunk:
    ord: int
    text: str
    n_tokens: int


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9`\"'(])")


def _blocks(text: str) -> list[str]:
    """Split into paragraphs, keeping fenced code blocks and tables whole."""
    blocks: list[str] = []
    cur: list[str] = []
    in_code = False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            in_code = not in_code
            cur.append(line)
            continue
        if not in_code and not line.strip():
            if cur:
                blocks.append("\n".join(cur))
                cur = []
            continue
        if not in_code and line.lstrip().startswith("#") and cur:
            blocks.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur:
        blocks.append("\n".join(cur))
    return [b for b in blocks if b.strip()]


def _is_table(block: str) -> bool:
    lines = block.strip().split("\n")
    return len(lines) >= 3 and all("|" in ln for ln in lines[:3])


def _split_large(block: str, limit: int) -> list[str]:
    if count_tokens(block) <= limit:
        return [block]
    if _is_table(block):
        lines = block.strip().split("\n")
        header = "\n".join(lines[:2])
        parts, cur = [], header
        for row in lines[2:]:
            cand = cur + "\n" + row
            if count_tokens(cand) > limit and cur != header:
                parts.append(cur)
                cur = header + "\n" + row
            else:
                cur = cand
        parts.append(cur)
        return [p for part in parts for p in _hard_split(part, limit)]
    pieces = _SENTENCE.split(block) if "```" not in block else block.split("\n")
    joiner = " " if "```" not in block else "\n"
    out, cur = [], ""
    for p in pieces:
        cand = (cur + joiner + p) if cur else p
        if count_tokens(cand) > limit and cur:
            out.append(cur)
            cur = p
        else:
            cur = cand
    if cur:
        out.append(cur)
    return [p for part in out for p in _hard_split(part, limit)]


def _hard_split(text: str, limit: int) -> list[str]:
    toks = encode(text)
    if len(toks) <= limit:
        return [text]
    return [decode(toks[i : i + limit]) for i in range(0, len(toks), limit)]


def chunk_text(text: str, chunk_size: int, overlap: int, title: str | None = None) -> list[Chunk]:
    prefix = f"{title}\n\n" if title else ""
    prefix_tokens = count_tokens(prefix) if prefix else 0
    limit = max(32, chunk_size - prefix_tokens)

    blocks: list[tuple[str, int]] = []
    for b in _blocks(text):
        for part in _split_large(b, limit):
            blocks.append((part, count_tokens(part)))

    chunks: list[Chunk] = []
    cur: list[tuple[str, int]] = []
    cur_tokens = 0

    def flush() -> None:
        body = "\n\n".join(b for b, _ in cur)
        full = prefix + body
        chunks.append(Chunk(ord=len(chunks), text=full, n_tokens=count_tokens(full)))

    for block, n in blocks:
        if cur and cur_tokens + n > limit:
            flush()
            # Carry trailing blocks into the next chunk as overlap.
            carry: list[tuple[str, int]] = []
            carried = 0
            for b, bn in reversed(cur):
                if carried + bn > overlap:
                    break
                carry.insert(0, (b, bn))
                carried += bn
            cur, cur_tokens = carry, carried
            if cur_tokens + n > limit:
                cur, cur_tokens = [], 0
        cur.append((block, n))
        cur_tokens += n
    if cur:
        flush()
    return chunks
