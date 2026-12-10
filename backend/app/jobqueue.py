"""Background jobs on Redis (RQ). The API only enqueues; workers do every slow step.

Two queues: "ingest" (parse, chunk, embed) and "eval" (draft questions, answer, judge).
Jobs retry on failure. With INLINE_JOBS=true they run in-process instead (tests, CLI).
"""

from __future__ import annotations

import uuid
from functools import lru_cache
from typing import Any, Callable

from app.config import get_settings
from app.db import execute, one, tenant_tx

INGEST = "ingest"
EVAL = "eval"


@lru_cache
def _redis():
    from redis import Redis

    return Redis.from_url(get_settings().redis_url)


def queue(name: str):
    from rq import Queue

    return Queue(name, connection=_redis(), default_timeout=3600)


def enqueue(name: str, fn: Callable[..., Any], *args: Any, retries: int = 2) -> None:
    if get_settings().inline_jobs:
        fn(*args)
        return
    from rq import Retry

    queue(name).enqueue(fn, *args, retry=Retry(max=retries, interval=[10, 60]) if retries else None,
                        job_timeout=3600, result_ttl=3600, failure_ttl=7 * 24 * 3600)


# ---------------------------------------------------------------- job records (what a 202 hands back)

def create_job(conn, org_id: str, kind: str, ref_id: str | None) -> str:
    row = one(conn, "INSERT INTO jobs (org_id, kind, ref_id) VALUES (:o, :k, :r) RETURNING job_id",
              {"o": org_id, "k": kind, "r": ref_id})
    return str(row["job_id"])


def set_job(org_id: str, job_id: str | None, status: str, error: str | None = None) -> None:
    if not job_id:
        return
    with tenant_tx(org_id) as conn:
        execute(conn, "UPDATE jobs SET status = :s, error = :e, updated_at = now() WHERE job_id = :j",
                {"s": status, "e": error, "j": job_id})


def set_run_job(org_id: str, run_id: str, status: str, error: str | None = None) -> None:
    """Keep the run's job row (kind 'run', created by POST /runs) in step with the run itself."""
    with tenant_tx(org_id) as conn:
        execute(conn, "UPDATE jobs SET status = :s, error = :e, updated_at = now() "
                      "WHERE kind = 'run' AND ref_id = :r AND status IN ('queued', 'running')",
                {"s": status, "e": error, "r": run_id})


def new_id() -> str:
    return str(uuid.uuid4())
