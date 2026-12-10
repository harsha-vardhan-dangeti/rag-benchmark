"""The org's monthly token limit (Settings → Run limits).

A month is the current calendar month in UTC. Every token recorded in usage_events counts: embedding, answering,
judging and drafting. Runs and question drafting refuse to start once the limit is used up, and a run that is
already going stops at its next batch (with status budget_exceeded). Indexing is never blocked, so a document set
can't be left half-indexed, but its tokens still count. Local models record no tokens, so offline mode never hits
the limit.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.engine import Connection

from app.db import one, scalar


@dataclass
class MonthlyUsage:
    used: int
    limit: int | None

    @property
    def remaining(self) -> int | None:
        return None if self.limit is None else max(0, self.limit - self.used)

    @property
    def exhausted(self) -> bool:
        return self.limit is not None and self.used >= self.limit

    def message(self) -> str:
        return (f"Your team's monthly token limit is used up ({self.used:,} of {self.limit:,} tokens this month). "
                "Raise it in Settings, or wait until the 1st (UTC).")


def tokens_this_month(conn: Connection) -> int:
    """Tokens recorded for the current org (row-level security picks it) since the start of this UTC month."""
    return int(scalar(conn, """
        SELECT coalesce(sum(tokens), 0) FROM usage_events
        WHERE created_at >= date_trunc('month', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'""") or 0)


def monthly_usage(conn: Connection, org_id: str) -> MonthlyUsage:
    org = one(conn, "SELECT settings FROM orgs WHERE org_id = :o", {"o": org_id})
    raw = ((org or {}).get("settings") or {}).get("monthly_token_limit")
    limit = int(raw) if raw else None
    return MonthlyUsage(used=tokens_this_month(conn), limit=limit)
