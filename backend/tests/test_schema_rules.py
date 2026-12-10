"""Rules the database itself enforces."""

import pytest
from sqlalchemy.exc import IntegrityError

from app.db import admin_tx, one


@pytest.mark.parametrize("source_type, allowed", [("upload", True), ("github", True), ("local", True), ("drive", False)])
def test_only_working_document_sources_are_allowed(source_type, allowed):
    """Google Drive is not supported, so the schema refuses it rather than storing a set nothing will fetch."""

    def insert():
        with admin_tx() as conn:
            org = one(conn, "INSERT INTO orgs (name) VALUES ('pytest-sources') RETURNING org_id")
            project = one(conn, "INSERT INTO projects (org_id, name) VALUES (:o, 'p') RETURNING project_id",
                          {"o": org["org_id"]})
            one(conn, "INSERT INTO document_sets (org_id, project_id, name, source_type) VALUES (:o, :p, 'd', :s) "
                      "RETURNING document_set_id", {"o": org["org_id"], "p": project["project_id"], "s": source_type})

    if allowed:
        insert()  # conftest removes orgs named pytest-%
    else:
        with pytest.raises(IntegrityError):
            insert()
