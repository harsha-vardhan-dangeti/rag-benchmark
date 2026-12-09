"""Runtime configuration, read from environment variables (and a .env file in the repo root)."""

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEV_SECRET = "change-me-in-production-please-32b"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # Postgres. The app role is subject to row-level security; the admin role runs
    # migrations and the few lookups that happen before an org is known (auth, API tokens).
    database_url: str = "postgresql+psycopg://rag_app:rag_app@localhost:55432/ragbench"
    admin_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:55432/ragbench"
    redis_url: str = "redis://localhost:56379/0"

    # Auth. "dev" signs every request in as a local dev user in a default org.
    # "supabase" verifies the Supabase JWT sent by the web app.
    auth_mode: str = "dev"
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    dev_user_id: str = "dev-user"
    dev_user_email: str = "dev@localhost"

    # Secret used to encrypt bring-your-own model keys at rest.
    app_secret: str = DEV_SECRET

    # Storage: "local" keeps raw files on disk; "supabase" uses Supabase Storage.
    storage_backend: str = "local"
    storage_dir: Path = REPO_ROOT / ".data" / "storage"
    supabase_service_key: str = ""
    supabase_bucket: str = "documents"
    model_cache_dir: Path = REPO_ROOT / ".data" / "models"

    # LLM provider. With no key the system runs in offline mode: local embeddings,
    # an extractive answerer, and retrieval-only metrics (no LLM judge).
    openai_api_key: str = ""
    openai_base_url: str = ""
    default_embedding_model: str = ""  # empty -> openai:text-embedding-3-small if key else local
    default_answer_model: str = ""  # empty -> openai:gpt-4o-mini if key else local:extractive
    default_judge_model: str = ""  # empty -> openai:gpt-4o if key else none
    judge_backend: str = "builtin"  # "builtin" (RAGAS metric definitions) or "ragas"

    # Cost reporting.
    usd_to_inr: float = 84.0
    default_token_budget: int = 2_000_000

    cors_origins: str = "http://localhost:5180,http://127.0.0.1:5180"

    # Run inline instead of through Redis (tests, `make eval` without workers).
    inline_jobs: bool = False

    @model_validator(mode="after")
    def _real_secret_outside_dev(self) -> "Settings":
        # The secret encrypts customers' model keys; the built-in one is public in this repo.
        if self.auth_mode != "dev" and (self.app_secret == DEV_SECRET or len(self.app_secret) < 32):
            raise ValueError("Set APP_SECRET to a random string of at least 32 characters when AUTH_MODE is not dev.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
