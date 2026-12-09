"""Database access.

Two engines:
  * app engine   - connects as rag_app, which is subject to row-level security. Every
                   transaction sets app.org_id, so queries only ever see one tenant's rows.
  * admin engine - connects as the database owner. Used for migrations and the few lookups
                   that happen before the org is known (resolving a user or an API token).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from app.config import get_settings


@lru_cache
def app_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=10)


@lru_cache
def admin_engine() -> Engine:
    return create_engine(get_settings().admin_database_url, pool_pre_ping=True, pool_size=3)


@contextmanager
def tenant_tx(org_id: uuid.UUID | str) -> Iterator[Connection]:
    """A transaction in which row-level security limits every query to one org."""
    with app_engine().begin() as conn:
        conn.execute(text("SELECT set_config('app.org_id', :org, true)"), {"org": str(org_id)})
        conn.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
        yield conn


@contextmanager
def admin_tx() -> Iterator[Connection]:
    with admin_engine().begin() as conn:
        yield conn


def _encode(params: Mapping[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in (params or {}).items():
        out[k] = json.dumps(v) if isinstance(v, dict) else v
    return out


def rows(conn: Connection, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in conn.execute(text(sql), _encode(params))]


def one(conn: Connection, sql: str, params: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    r = conn.execute(text(sql), _encode(params)).first()
    return dict(r._mapping) if r else None


def scalar(conn: Connection, sql: str, params: Mapping[str, Any] | None = None) -> Any:
    return conn.execute(text(sql), _encode(params)).scalar()


def execute(conn: Connection, sql: str, params: Mapping[str, Any] | None = None) -> int:
    return conn.execute(text(sql), _encode(params)).rowcount


def vec_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"
