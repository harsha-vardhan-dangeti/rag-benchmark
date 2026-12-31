"""Request and response models. The web app's TypeScript types are generated from these."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class Me(BaseModel):
    user_id: str
    email: str | None
    org_id: UUID
    org_name: str
    role: str
    auth_mode: str
    offline_mode: bool
    default_embedding_model: str
    default_answer_model: str
    default_judge_model: str | None


class GateConfig(BaseModel):
    floors: dict[str, float] = Field(default_factory=lambda: {"hit_rate": 0.6, "mrr": 0.4})
    max_drop: float = Field(0.05, ge=0, le=1)
    ci_subset: int = Field(20, ge=1, le=500)


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""


class ProjectPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = None
    gate_config: GateConfig | None = None


class VerdictSetup(BaseModel):
    name: str
    quality: float | None = None
    recommended: bool = False


class ProjectVerdict(BaseModel):
    run_id: UUID
    created_at: datetime
    n_questions: int | None = None
    setups: list[VerdictSetup]


class ProjectOut(BaseModel):
    project_id: UUID
    name: str
    description: str
    gate_config: GateConfig
    created_at: datetime
    n_document_sets: int = 0
    n_test_sets: int = 0
    n_runs: int = 0
    last_run: dict[str, Any] | None = None
    # The newest completed run's verdict, for the projects list: which setup it recommends and how each one scored.
    verdict: ProjectVerdict | None = None


class IndexOut(BaseModel):
    chunk_config_id: UUID
    chunk_size: int
    overlap: int
    embedding_model: str
    status: str
    n_chunks: int
    n_tokens: int
    error: str | None


class DocumentOut(BaseModel):
    document_id: UUID
    filename: str
    title: str | None
    source_url: str | None
    n_chars: int
    content_hash: str
    parsed: bool


class DocumentSetOut(BaseModel):
    document_set_id: UUID
    project_id: UUID
    name: str
    source_type: Literal["upload", "github", "local"]
    source_uri: str | None
    status: str
    error: str | None
    created_at: datetime
    n_documents: int
    indexes: list[IndexOut] = []


class DocumentSetDetail(DocumentSetOut):
    documents: list[DocumentOut] = []


class GithubSource(BaseModel):
    name: str = Field(min_length=1)
    repo: str = Field(description="owner/repo", pattern=r"^[\w.-]+/[\w.-]+$")
    path: str = ""
    ref: str = "main"
    max_files: int = Field(300, ge=1, le=2000)


class DemoOut(BaseModel):
    project_id: UUID
    created: bool


class Accepted(BaseModel):
    job_id: UUID
    id: UUID = Field(description="The id of the object being built (document set, test set or run).")
    status: str = "queued"


class DraftRequest(BaseModel):
    document_set_id: UUID
    name: str = "Draft test set"
    n_questions: int = Field(40, ge=1, le=300)


class TestCaseImport(BaseModel):
    question: str
    reference_answer: str
    evidence: str | None = None
    source_filename: str | None = None
    in_ci_subset: bool = False


class TestSetImport(BaseModel):
    document_set_id: UUID
    name: str
    cases: list[TestCaseImport]
    drafted_by: str | None = None


class TestCaseIn(BaseModel):
    question: str = Field(min_length=3)
    reference_answer: str = Field(min_length=1)
    evidence: str | None = None
    source_document_id: UUID | None = None


class TestCasePatch(BaseModel):
    question: str | None = Field(None, min_length=3)
    reference_answer: str | None = Field(None, min_length=1)
    evidence: str | None = None
    review_status: Literal["pending", "approved", "deleted"] | None = None
    in_ci_subset: bool | None = None


class TestCaseOut(BaseModel):
    test_case_id: UUID
    test_set_id: UUID
    position: int
    question: str
    reference_answer: str
    evidence: str | None
    source_document_id: UUID | None
    source_title: str | None = None
    source_url: str | None = None
    source_excerpt: str | None = None
    review_status: str
    origin: str
    edited: bool
    in_ci_subset: bool


class TestSetOut(BaseModel):
    test_set_id: UUID
    project_id: UUID
    document_set_id: UUID
    name: str
    version: int
    status: str
    parent_id: UUID | None
    drafted_by: str | None
    error: str | None
    frozen_at: datetime | None
    created_at: datetime
    counts: dict[str, int] = {}


class TestSetDetail(TestSetOut):
    cases: list[TestCaseOut] = []


SearchMode = Literal["vector", "keyword", "hybrid"]


class SetupConfig(BaseModel):
    chunk_size: int = Field(512, ge=64, le=8192)
    overlap: int = Field(64, ge=0, le=2048)
    search_mode: SearchMode = "vector"
    top_k: int = Field(5, ge=1, le=50)
    reranker: str | None = None
    rerank_candidates: int = Field(20, ge=1, le=200)
    embedding_model: str
    answer_model: str

    @field_validator("overlap")
    @classmethod
    def _overlap(cls, v: int, info):  # noqa: ANN001
        size = info.data.get("chunk_size", 512)
        if v >= size:
            raise ValueError("overlap must be smaller than chunk_size")
        return v


class SetupIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    config: SetupConfig


class SetupOut(BaseModel):
    setup_id: UUID
    project_id: UUID
    name: str
    config: dict[str, Any]
    archived: bool
    created_at: datetime
    index_ready: bool = False


class RunIn(BaseModel):
    project_id: UUID
    test_set_id: UUID | None = Field(None, description="Defaults to the project's newest frozen test set.")
    setup_ids: list[UUID] | None = Field(None, description="Defaults to every active setup.")
    token_budget: int | None = Field(None, ge=1000)
    subset: int | None = Field(None, ge=1, description="Answer only this many questions (the CI subset).")
    trigger: Literal["ui", "ci", "cli"] = "ui"
    git_sha: str | None = None
    git_ref: str | None = None


class RunOut(BaseModel):
    run_id: UUID
    project_id: UUID
    test_set_id: UUID
    test_set_version: int | None = None
    test_set_name: str | None = None
    setup_ids: list[UUID]
    status: str
    trigger: str
    git_sha: str | None
    git_ref: str | None
    subset: int | None
    token_budget: int
    tokens_used: int
    cost_usd: float
    jobs_total: int
    jobs_done: int
    summary: dict[str, Any] | None
    snapshot: dict[str, Any]
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    is_baseline: bool = False
    job_id: UUID | None = Field(None, description="The background job for this run; GET /jobs/{job_id} follows it too.")


class RunResultOut(BaseModel):
    result_id: UUID
    setup_id: UUID
    test_case_id: UUID
    question: str
    reference_answer: str
    evidence: str | None
    answer: str | None
    contexts: list[dict[str, Any]]
    scores: dict[str, Any]
    quality: float | None
    latency_ms: int | None
    retrieval_ms: int | None
    tokens_in: int
    tokens_out: int
    judge_tokens: int
    cost_usd: float
    error: str | None


class ResultsPage(BaseModel):
    total: int
    items: list[RunResultOut]


CompareGroup = Literal["only_a", "only_b", "both_fail", "both_pass"]


class CompareSide(BaseModel):
    """One setup's answer to one question."""

    answer: str | None
    contexts: list[dict[str, Any]]
    evidence_rank: int | None = Field(description="Where the passage with the evidence quote came, 1-based; null if not retrieved or no quote.")
    quality: float | None
    scores: dict[str, Any]
    latency_ms: int | None
    cost_usd: float
    error: str | None


class CompareItem(BaseModel):
    test_case_id: UUID
    position: int
    question: str
    reference_answer: str
    evidence: str | None
    a: CompareSide
    b: CompareSide


class CompareSetupStats(BaseModel):
    """A setup's figures over the compared questions only."""

    setup_id: UUID
    name: str
    quality: float | None
    p95_latency_ms: int | None
    cost_usd_per_q: float | None
    cost_inr_per_q: float | None


class CompareSummary(BaseModel):
    compared: int = Field(description="Questions both setups answered.")
    counts: dict[str, int]
    a: CompareSetupStats
    b: CompareSetupStats


class CompareOut(BaseModel):
    summary: CompareSummary
    group: CompareGroup | None
    total: int
    items: list[CompareItem]


class GateOut(BaseModel):
    run_id: UUID
    passed: bool
    reasons: list[str]
    checks: list[dict[str, Any]]
    worst_questions: list[dict[str, Any]]
    summary: dict[str, Any] | None


class BaselineIn(BaseModel):
    run_id: UUID
    setup_ids: list[UUID] | None = None


class BaselineOut(BaseModel):
    setup_id: UUID
    setup_name: str | None
    run_id: UUID
    set_by: str | None
    set_at: datetime


class HistoryPoint(BaseModel):
    run_id: UUID
    created_at: datetime
    trigger: str
    git_sha: str | None
    setup_id: UUID
    setup_name: str
    quality: float | None
    metrics: dict[str, float]


class OrgSettings(BaseModel):
    default_token_budget: int = Field(2_000_000, ge=1000)
    monthly_token_limit: int | None = Field(None, ge=1000)
    judge_model: str | None = None


class SettingsOut(BaseModel):
    org_id: UUID
    org_name: str
    settings: OrgSettings
    openai_key_hint: str | None
    server_openai_key: bool
    usage_30d: list[dict[str, Any]]
    tokens_30d: int
    cost_30d_usd: float
    tokens_this_month: int = Field(0, description="Tokens used since the 1st of this month (UTC), counted against monthly_token_limit.")


class KeyIn(BaseModel):
    api_key: str = Field(min_length=10)


class ApiTokenIn(BaseModel):
    project_id: UUID
    name: str = Field(min_length=1, max_length=60)


class ApiTokenOut(BaseModel):
    token_id: UUID
    project_id: UUID
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None
    token: str | None = Field(None, description="Shown once, when the token is created.")
