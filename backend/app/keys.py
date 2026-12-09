"""Encrypt bring-your-own model keys at rest, and resolve the key an org's jobs should use."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet

from app.config import get_settings
from app.db import one, tenant_tx
from app.llm.adapter import LLMClient


def _fernet() -> Fernet:
    key = hashlib.sha256(get_settings().app_secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def hint(value: str) -> str:
    return f"{value[:3]}…{value[-4:]}" if len(value) > 10 else "set"


def org_openai_key(org_id: str) -> str | None:
    with tenant_tx(org_id) as conn:
        row = one(conn, "SELECT ciphertext FROM org_secrets WHERE name = 'openai_api_key'")
    return decrypt(row["ciphertext"]) if row else None


def llm_for_org(org_id: str) -> LLMClient:
    return LLMClient(org_openai_key(org_id))
