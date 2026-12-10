from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app import demo
from app.auth import Principal, require_user
from app.schemas import DemoOut

router = APIRouter(tags=["projects"])


@router.post("/demo", response_model=DemoOut)
def load_demo(p: Principal = Depends(require_user)) -> DemoOut:
    """Add the Kubernetes example project to your workspace, or return it if it's already there.

    Indexing runs in the background; the drafted questions arrive waiting for your review."""
    if not demo.available():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The example data isn't on this server (data/k8s-docs is missing).")
    project_id, created = demo.load_demo(p)
    return DemoOut(project_id=project_id, created=created)
