import os
import uuid

# Each test session gets its own dev user, so its own org; jobs run in-process.
os.environ["DEV_USER_ID"] = f"pytest-{uuid.uuid4().hex[:8]}"
os.environ["DEV_USER_EMAIL"] = "pytest@localhost"
os.environ["INLINE_JOBS"] = "true"
os.environ["OPENAI_API_KEY"] = ""
os.environ["STORAGE_DIR"] = f"/tmp/ragbench-pytest-{os.getpid()}"

import pytest  # noqa: E402

from app.db import admin_tx, execute, rows  # noqa: E402
from app.migrate import migrate  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    migrate(verbose=False)
    yield
    # Remove the orgs this session created.
    with admin_tx() as conn:
        orgs = rows(conn, "SELECT org_id FROM members WHERE user_id LIKE :u", {"u": os.environ["DEV_USER_ID"] + "%"})
        orgs += rows(conn, "SELECT org_id FROM orgs WHERE name LIKE 'pytest-%'")
        for o in orgs:
            execute(conn, "DELETE FROM runs WHERE org_id = :o", {"o": o["org_id"]})
            execute(conn, "DELETE FROM orgs WHERE org_id = :o", {"o": o["org_id"]})
