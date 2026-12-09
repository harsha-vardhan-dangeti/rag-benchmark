"""Object storage for raw uploaded files: local disk by default, Supabase Storage in production."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx

from app.config import get_settings


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def put(self, key: str, data: bytes) -> str:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return (self.root / key).read_bytes()


class SupabaseStorage:
    def __init__(self, url: str, service_key: str, bucket: str):
        self.base = f"{url.rstrip('/')}/storage/v1/object/{bucket}"
        self.headers = {"Authorization": f"Bearer {service_key}", "apikey": service_key}

    def put(self, key: str, data: bytes) -> str:
        r = httpx.post(f"{self.base}/{key}", content=data, headers={**self.headers, "x-upsert": "true"}, timeout=60)
        r.raise_for_status()
        return key

    def get(self, key: str) -> bytes:
        r = httpx.get(f"{self.base}/{key}", headers=self.headers, timeout=60)
        r.raise_for_status()
        return r.content


def get_storage():
    s = get_settings()
    if s.storage_backend == "supabase":
        return SupabaseStorage(s.supabase_url, s.supabase_service_key, s.supabase_bucket)
    return LocalStorage(s.storage_dir)


def object_key(org_id: str, document_set_id: str, digest: str, filename: str) -> str:
    safe = filename.replace("/", "__")[-120:]
    return f"{org_id}/{document_set_id}/{digest[:16]}-{safe}"
