"""Apply SQL migrations in backend/migrations in order. Idempotent: applied files are recorded."""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db import admin_engine

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def migrate(verbose: bool = True) -> list[str]:
    applied: list[str] = []
    with admin_engine().begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())"))
        conn.execute(text("SELECT pg_advisory_xact_lock(424242)"))
        done = {r[0] for r in conn.execute(text("SELECT name FROM schema_migrations"))}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in done:
                continue
            # Run through the raw driver with no parameters, so '%' in SQL is left alone.
            conn.connection.driver_connection.execute(path.read_text())
            conn.execute(text("INSERT INTO schema_migrations (name) VALUES (:n)"), {"n": path.name})
            applied.append(path.name)
            if verbose:
                print(f"applied {path.name}")
        _sync_app_role_password(conn)
    if verbose and not applied:
        print("database is up to date")
    return applied


def _sync_app_role_password(conn) -> None:
    """001_init.sql creates rag_app with a placeholder password. Give it the password in DATABASE_URL,
    so a production database (RDS) never keeps the placeholder."""
    url = make_url(get_settings().database_url)
    if url.username == "rag_app" and url.password and url.password != "rag_app":
        conn.connection.driver_connection.execute(
            "ALTER ROLE rag_app PASSWORD " + conn.connection.driver_connection.execute(
                "SELECT quote_literal(%s)", (url.password,)).fetchone()[0])


if __name__ == "__main__":
    migrate()
    sys.exit(0)
