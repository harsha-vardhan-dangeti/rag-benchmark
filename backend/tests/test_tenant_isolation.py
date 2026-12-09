"""Row-level security: prove one org cannot read or write another org's rows, even with a query
that forgets the WHERE clause."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.db import admin_tx, app_engine, execute, one, rows, tenant_tx


@pytest.fixture()
def two_orgs():
    with admin_tx() as conn:
        a = one(conn, "INSERT INTO orgs (name) VALUES (:n) RETURNING org_id", {"n": f"pytest-a-{uuid.uuid4().hex[:6]}"})["org_id"]
        b = one(conn, "INSERT INTO orgs (name) VALUES (:n) RETURNING org_id", {"n": f"pytest-b-{uuid.uuid4().hex[:6]}"})["org_id"]
    with tenant_tx(a) as conn:
        pa = one(conn, "INSERT INTO projects (org_id, name) VALUES (:o, 'secret A') RETURNING project_id", {"o": a})["project_id"]
        ds = one(conn, "INSERT INTO document_sets (org_id, project_id, name) VALUES (:o, :p, 'docs') RETURNING document_set_id",
                 {"o": a, "p": pa})["document_set_id"]
        execute(conn, "INSERT INTO documents (org_id, document_set_id, filename, storage_path, content_hash, text) "
                      "VALUES (:o, :d, 'hr.md', 'x', 'h', 'salary bands')", {"o": a, "d": ds})
    yield a, b, pa


def test_other_org_sees_nothing(two_orgs):
    a, b, pa = two_orgs
    with tenant_tx(b) as conn:
        # No WHERE clause at all: RLS still filters to org B.
        assert rows(conn, "SELECT * FROM projects WHERE name = 'secret A'") == []
        assert rows(conn, "SELECT * FROM documents WHERE text = 'salary bands'") == []
        assert one(conn, "SELECT * FROM projects WHERE project_id = :p", {"p": pa}) is None
    with tenant_tx(a) as conn:
        assert one(conn, "SELECT name FROM projects WHERE project_id = :p", {"p": pa})["name"] == "secret A"


def test_other_org_cannot_update_or_delete(two_orgs):
    a, b, pa = two_orgs
    with tenant_tx(b) as conn:
        assert execute(conn, "UPDATE projects SET name = 'pwned' WHERE project_id = :p", {"p": pa}) == 0
        assert execute(conn, "DELETE FROM projects WHERE project_id = :p", {"p": pa}) == 0
    with tenant_tx(a) as conn:
        assert one(conn, "SELECT name FROM projects WHERE project_id = :p", {"p": pa})["name"] == "secret A"


def test_cannot_insert_rows_into_another_org(two_orgs):
    a, b, pa = two_orgs
    with pytest.raises(ProgrammingError, match="row-level security"):
        with tenant_tx(b) as conn:
            execute(conn, "INSERT INTO projects (org_id, name) VALUES (:o, 'planted')", {"o": a})


def test_no_org_context_means_no_rows(two_orgs):
    with app_engine().begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM projects")).scalar() == 0
