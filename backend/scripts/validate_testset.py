"""Check a test-set file: every evidence quote must appear in its source document.

    uv run python scripts/validate_testset.py ../data/k8s_testset.json ../data/k8s-docs
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.evaluation.metrics import evidence_in_chunk
from app.rag.parsing import parse


def main(testset: str, docs_root: str) -> int:
    data = json.loads(Path(testset).read_text())
    root = Path(docs_root)
    bad = 0
    for i, c in enumerate(data["cases"], start=1):
        path = root / c["source_filename"]
        if not path.exists():
            print(f"[{i}] missing source file {c['source_filename']}")
            bad += 1
            continue
        text = parse(c["source_filename"], path.read_bytes()).text
        if not evidence_in_chunk(c["evidence"], text):
            print(f"[{i}] evidence not found in {c['source_filename']}: {c['evidence'][:90]}")
            bad += 1
    n = len(data["cases"])
    ci = sum(1 for c in data["cases"] if c.get("ci"))
    print(f"{n} cases, {ci} in the CI subset, {n - bad} verified, {bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
