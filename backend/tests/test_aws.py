"""The AWS pieces, without AWS: Cognito ID tokens signed by a key made here, and S3 through moto."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

import app.auth as auth
from app.config import get_settings

POOL = "ap-south-1_TESTPOOL"
CLIENT = "test-client-id"
ISSUER = f"https://cognito-idp.ap-south-1.amazonaws.com/{POOL}"

private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJWKS:
    """Stands in for the pool's public JWKS: always returns the public half of private_key."""

    def get_signing_key_from_jwt(self, token):
        return type("Key", (), {"key": private_key.public_key()})()


@pytest.fixture
def cognito(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_CLIENT_ID", CLIENT)
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("APP_SECRET", "x" * 40)
    get_settings.cache_clear()
    monkeypatch.setattr(auth, "_jwks_client", lambda url: FakeJWKS())
    yield
    get_settings.cache_clear()


def token(key=private_key, **overrides):
    now = int(time.time())
    claims = {"sub": "cognito-user-1", "email": "a@example.com", "aud": CLIENT, "iss": ISSUER,
              "token_use": "id", "iat": now, "exp": now + 3600} | overrides
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


def test_cognito_settings_must_be_complete(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv("APP_SECRET", "x" * 40)
    monkeypatch.delenv("COGNITO_USER_POOL_ID", raising=False)
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="COGNITO_USER_POOL_ID"):
        get_settings()
    get_settings.cache_clear()


def test_valid_cognito_id_token(cognito):
    claims = auth._verify_cognito(token())
    assert claims["sub"] == "cognito-user-1" and claims["email"] == "a@example.com"


@pytest.mark.parametrize("bad, reason", [
    ({"aud": "another-app"}, "Audience"),
    ({"iss": "https://cognito-idp.ap-south-1.amazonaws.com/other-pool"}, "issuer"),
    ({"exp": int(time.time()) - 10}, "expired"),
    ({"token_use": "access"}, "ID token"),
])
def test_cognito_token_rejected(cognito, bad, reason):
    with pytest.raises(HTTPException) as e:
        auth._verify_cognito(token(**bad))
    assert e.value.status_code == 401 and reason.lower() in e.value.detail.lower()


def test_cognito_token_signed_by_another_key(cognito):
    with pytest.raises(HTTPException) as e:
        auth._verify_cognito(token(key=other_key))
    assert e.value.status_code == 401


def test_request_without_token_needs_sign_in(cognito):
    with pytest.raises(HTTPException) as e:
        auth.get_principal(authorization=None, x_org_id=None)
    assert e.value.status_code == 401


def test_s3_storage_round_trip(monkeypatch):
    from moto import mock_aws

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET", "ragbench-test-docs")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    get_settings.cache_clear()
    try:
        with mock_aws():
            import boto3

            from app.storage import S3Storage, get_storage

            boto3.client("s3", region_name="ap-south-1").create_bucket(
                Bucket="ragbench-test-docs", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
            storage = get_storage()
            assert isinstance(storage, S3Storage)
            storage.put("org/set/abc-guide.md", b"# Guide")
            assert storage.get("org/set/abc-guide.md") == b"# Guide"
    finally:
        get_settings.cache_clear()
