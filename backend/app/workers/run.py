"""Start a worker:  python -m app.workers.run [ingest] [eval] [all]   (default: all)

Uses RQ's SimpleWorker (no fork per job), so the local embedding and reranker models load
once and stay in memory, and macOS fork-safety issues with ONNX runtime are avoided.
"""

from __future__ import annotations

import sys

from rq import SimpleWorker

from app.jobqueue import EVAL, INGEST, _redis


def main() -> None:
    queues = {"ingest": [INGEST], "eval": [EVAL], "all": [INGEST, EVAL]}
    args = sys.argv[1:] or ["all"]
    unknown = [a for a in args if a not in queues]
    if unknown:
        sys.exit(f"Unknown queue {', '.join(unknown)}; use ingest, eval or all.")
    names = list(dict.fromkeys(q for a in args for q in queues[a]))
    worker = SimpleWorker(names, connection=_redis())
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
