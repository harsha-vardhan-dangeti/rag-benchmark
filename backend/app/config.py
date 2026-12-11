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
    # "cognito" verifies the Amazon Cognito ID token the web app sends.
    auth_mode: str = "dev"
    aws_region: str = "ap-south-1"
    cognito_user_pool_id: str = ""
    cognito_client_id: str = ""
    dev_user_id: str = "dev-user"
    dev_user_email: str = "dev@localhost"

    # Secret used to encrypt bring-your-own model keys at rest.
    app_secret: str = DEV_SECRET

    # Storage: "local" keeps raw files on disk; "s3" uses an S3 bucket (credentials come from the
    # EC2 instance role, or the usual AWS environment variables).
    storage_backend: str = "local"
    storage_dir: Path = REPO_ROOT / ".data" / "storage"
    s3_bucket: str = ""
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
        if self.auth_mode not in ("dev", "cognito"):
            raise ValueError("AUTH_MODE must be dev or cognito.")
        if self.auth_mode == "cognito" and not (self.cognito_user_pool_id and self.cognito_client_id):
            raise ValueError("Set COGNITO_USER_POOL_ID and COGNITO_CLIENT_ID when AUTH_MODE is cognito.")
        if self.storage_backend not in ("local", "s3"):
            raise ValueError("STORAGE_BACKEND must be local or s3.")
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise ValueError("Set S3_BUCKET when STORAGE_BACKEND is s3.")
        return self

    @property
    def cognito_issuer(self) -> str:
        return f"https://cognito-idp.{self.aws_region}.amazonaws.com/{self.cognito_user_pool_id}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
