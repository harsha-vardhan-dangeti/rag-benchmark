"""RAG Benchmark API. It creates jobs and reads results; it never waits on an LLM."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import demo, documents, projects, runs, settings, setups, test_sets
from app.config import get_settings

app = FastAPI(
    title="RAG Benchmark API",
    version="0.1.0",
    description="Upload your documents, and we tell you which RAG setup to ship.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (projects.router, documents.router, test_sets.router, setups.router, runs.router, settings.router, demo.router):
    app.include_router(r)


@app.get("/health", tags=["meta"])
def health() -> dict[str, str]:
    return {"status": "ok"}
