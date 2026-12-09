"""Helpers shared by the routers."""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.engine import Connection

from app.auth import Principal
from app.db import one


def not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def get_project(conn: Connection, p: Principal, project_id: str) -> dict[str, Any]:
    p.check_project(project_id)
    row = one(conn, "SELECT * FROM projects WHERE project_id = :p", {"p": str(project_id)})
    if not row:
        raise not_found("Project")
    return row


def get_owned(conn: Connection, p: Principal, table: str, key: str, value: str, what: str) -> dict[str, Any]:
    """Fetch a row (row-level security already limits it to the caller's org) and enforce token scope."""
    row = one(conn, f"SELECT * FROM {table} WHERE {key} = :v", {"v": str(value)})
    if not row:
        raise not_found(what)
    if "project_id" in row:
        p.check_project(str(row["project_id"]))
    return row


def excerpt(text: str | None, evidence: str | None, width: int = 700) -> str | None:
    """A window of the source document around the evidence quote."""
    if not text:
        return None
    pos = -1
    if evidence:
        words = re.findall(r"\w+", evidence)
        for n in (len(words), 8, 5):
            if n <= 0 or n > len(words):
                continue
            pattern = r"\W+".join(re.escape(w) for w in words[:n])
            m = re.search(pattern, text, re.I)
            if m:
                pos = m.start()
                break
    if pos < 0:
        return text[:width] + ("…" if len(text) > width else "")
    start = max(0, pos - width // 3)
    end = min(len(text), start + width)
    # Snap to whole lines (or at least whole words) so the excerpt doesn't open mid-word.
    if start > 0:
        nl = text.find("\n", start, pos)
        sp = text.find(" ", start, pos)
        start = nl + 1 if nl >= 0 else (sp + 1 if sp >= 0 else start)
    if end < len(text):
        sp = text.rfind(" ", pos, end)
        end = sp if sp > pos else end
    return ("…" if start > 0 else "") + text[start:end] + ("…" if end < len(text) else "")
