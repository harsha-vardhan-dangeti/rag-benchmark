"""Who is calling, and which org's rows they may see.

  * Web app: an Amazon Cognito ID token in `Authorization: Bearer <jwt>` (AUTH_MODE=cognito), or
    no header at all in local dev (AUTH_MODE=dev), where everyone is the dev user.
  * CI: a project-scoped API token `Authorization: Bearer rbk_...`. It can only reach its project.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, Header, HTTPException, status

from app.config import get_settings
from app.db import admin_tx, execute, one

TOKEN_PREFIX = "rbk_"


@dataclass
class Principal:
    org_id: str
    user_id: str
    email: str | None = None
    role: str = "member"
    kind: str = "user"  # "user" or "token"
    project_id: str | None = None  # set for API tokens: the only project they may touch

    def check_project(self, project_id: str) -> None:
        if self.project_id and str(project_id) != self.project_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This API token is scoped to another project.")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_api_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def _ensure_membership(user_id: str, email: str | None, org_hint: str | None) -> tuple[str, str]:
    """Find the user's org (or create a personal one on first sign-in). Runs as admin: the org
    is not known yet, so row-level security cannot be applied to this lookup."""
    with admin_tx() as conn:
        if org_hint:
            m = one(conn, "SELECT org_id, role FROM members WHERE user_id = :u AND org_id = :o", {"u": user_id, "o": org_hint})
            if not m:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of that org.")
            return str(m["org_id"]), m["role"]
        m = one(conn, "SELECT org_id, role FROM members WHERE user_id = :u ORDER BY created_at LIMIT 1", {"u": user_id})
        if m:
            return str(m["org_id"]), m["role"]
        name = f"{(email or user_id).split('@')[0]}'s team"
        org = one(conn, "INSERT INTO orgs (name) VALUES (:n) RETURNING org_id", {"n": name})
        execute(conn, "INSERT INTO members (org_id, user_id, email, role) VALUES (:o, :u, :e, 'owner')",
                {"o": org["org_id"], "u": user_id, "e": email})
        return str(org["org_id"]), "owner"


@lru_cache
def _jwks_client(url: str):
    return jwt.PyJWKClient(url)


def _verify_cognito(token: str) -> dict:
    """Check a Cognito ID token: signed by the user pool's key (RS256, from its public JWKS), issued
    by that pool, for this app client, not expired, and an ID token rather than an access token."""
    s = get_settings()
    try:
        key = _jwks_client(f"{s.cognito_issuer}/.well-known/jwks.json").get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=s.cognito_client_id,
                            issuer=s.cognito_issuer, options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Invalid session: {e}") from e
    if claims.get("token_use") != "id":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session: send the ID token, not the access token.")
    return claims


def get_principal(
    authorization: str | None = Header(default=None),
    x_org_id: str | None = Header(default=None),
) -> Principal:
    s = get_settings()
    token = authorization.split(" ", 1)[1].strip() if authorization and authorization.lower().startswith("bearer ") else None

    if token and token.startswith(TOKEN_PREFIX):
        with admin_tx() as conn:
            row = one(conn, "UPDATE api_tokens SET last_used_at = now() WHERE token_hash = :h AND revoked_at IS NULL "
                            "RETURNING org_id, project_id, name", {"h": hash_token(token)})
        if not row:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown or revoked API token.")
        return Principal(org_id=str(row["org_id"]), user_id=f"token:{row['name']}", kind="token",
                         project_id=str(row["project_id"]))

    if s.auth_mode == "dev":
        org_id, role = _ensure_membership(s.dev_user_id, s.dev_user_email, x_org_id)
        return Principal(org_id=org_id, user_id=s.dev_user_id, email=s.dev_user_email, role=role)

    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required.")
    claims = _verify_cognito(token)
    org_id, role = _ensure_membership(claims["sub"], claims.get("email"), x_org_id)
    return Principal(org_id=org_id, user_id=claims["sub"], email=claims.get("email"), role=role)


def require_user(p: Principal = Depends(get_principal)) -> Principal:
    """Endpoints that only people (not CI tokens) may call, such as settings."""
    if p.kind != "user":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "API tokens cannot call this endpoint.")
    return p
