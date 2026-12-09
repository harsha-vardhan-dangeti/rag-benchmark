"""Apply SQL migrations in backend/migrations in order. Idempotent: applied files are recorded."""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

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
    if verbose and not applied:
        print("database is up to date")
    return applied


if __name__ == "__main__":
    migrate()
    sys.exit(0)
