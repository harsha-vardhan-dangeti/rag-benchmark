"""Object storage for raw uploaded files: local disk by default, Amazon S3 in production."""

from __future__ import annotations

import hashlib
from pathlib import Path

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


class S3Storage:
    """Raw files in a private S3 bucket. boto3 finds credentials itself: on EC2 from the instance
    role, locally from AWS_PROFILE or the AWS_* environment variables."""

    def __init__(self, bucket: str, region: str):
        import boto3

        self.bucket = bucket
        self.client = boto3.client("s3", region_name=region)

    def put(self, key: str, data: bytes) -> str:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ServerSideEncryption="AES256")
        return key

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()


def get_storage():
    s = get_settings()
    if s.storage_backend == "s3":
        return S3Storage(s.s3_bucket, s.aws_region)
    return LocalStorage(s.storage_dir)


def object_key(org_id: str, document_set_id: str, digest: str, filename: str) -> str:
    safe = filename.replace("/", "__")[-120:]
    return f"{org_id}/{document_set_id}/{digest[:16]}-{safe}"
