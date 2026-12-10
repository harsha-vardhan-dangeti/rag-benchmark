"""Org settings: model keys (bring your own), budgets, API tokens for CI, metered spend."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import Principal, hash_token, new_api_token, require_user
from app.config import get_settings
from app.db import execute, one, rows, tenant_tx
from app.keys import encrypt, hint
from app.limits import tokens_this_month
from app.schemas import ApiTokenIn, ApiTokenOut, KeyIn, OrgSettings, SettingsOut

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def read_settings(p: Principal = Depends(require_user)) -> SettingsOut:
    with tenant_tx(p.org_id) as conn:
        org = one(conn, "SELECT * FROM orgs WHERE org_id = :o", {"o": p.org_id})
        key = one(conn, "SELECT hint FROM org_secrets WHERE name = 'openai_api_key'")
        usage = rows(conn, """SELECT kind, model, sum(tokens)::bigint AS tokens, sum(cost_usd)::float AS cost_usd
                              FROM usage_events WHERE created_at > now() - interval '30 days'
                              GROUP BY kind, model ORDER BY cost_usd DESC, tokens DESC""")
        month_tokens = tokens_this_month(conn)
    return SettingsOut(org_id=p.org_id, org_name=org["name"], settings=OrgSettings(**(org["settings"] or {})),
                       openai_key_hint=key["hint"] if key else None, server_openai_key=bool(get_settings().openai_api_key),
                       usage_30d=usage, tokens_30d=sum(u["tokens"] for u in usage),
                       cost_30d_usd=round(sum(u["cost_usd"] for u in usage), 6),
                       tokens_this_month=month_tokens)


@router.put("", response_model=SettingsOut)
def update_settings(body: OrgSettings, p: Principal = Depends(require_user)) -> SettingsOut:
    with tenant_tx(p.org_id) as conn:
        execute(conn, "UPDATE orgs SET settings = CAST(:s AS jsonb) WHERE org_id = :o",
                {"s": body.model_dump(), "o": p.org_id})
    return read_settings(p)


@router.put("/keys/openai", status_code=status.HTTP_204_NO_CONTENT)
def set_openai_key(body: KeyIn, p: Principal = Depends(require_user)) -> None:
    """Store the org's own OpenAI key, encrypted. Workers use it for this org's jobs."""
    with tenant_tx(p.org_id) as conn:
        execute(conn, """INSERT INTO org_secrets (org_id, name, ciphertext, hint) VALUES (:o, 'openai_api_key', :c, :h)
                         ON CONFLICT (org_id, name) DO UPDATE SET ciphertext = :c, hint = :h, updated_at = now()""",
                {"o": p.org_id, "c": encrypt(body.api_key.strip()), "h": hint(body.api_key.strip())})


@router.delete("/keys/openai", status_code=status.HTTP_204_NO_CONTENT)
def delete_openai_key(p: Principal = Depends(require_user)) -> None:
    with tenant_tx(p.org_id) as conn:
        execute(conn, "DELETE FROM org_secrets WHERE name = 'openai_api_key'")


@router.get("/api-tokens", response_model=list[ApiTokenOut])
def list_tokens(p: Principal = Depends(require_user)) -> list[ApiTokenOut]:
    with tenant_tx(p.org_id) as conn:
        return [ApiTokenOut(**r) for r in rows(conn, """SELECT token_id, project_id, name, prefix, created_at, last_used_at,
                                                         revoked_at FROM api_tokens ORDER BY created_at DESC""")]


@router.post("/api-tokens", response_model=ApiTokenOut, status_code=status.HTTP_201_CREATED)
def create_token(body: ApiTokenIn, p: Principal = Depends(require_user)) -> ApiTokenOut:
    """A project-scoped token for the GitHub Action. The secret is shown once."""
    token = new_api_token()
    with tenant_tx(p.org_id) as conn:
        if not one(conn, "SELECT 1 AS x FROM projects WHERE project_id = :p", {"p": str(body.project_id)}):
            raise HTTPException(404, "Project not found")
        row = one(conn, """INSERT INTO api_tokens (org_id, project_id, name, token_hash, prefix) VALUES (:o, :p, :n, :h, :x)
                           RETURNING token_id, project_id, name, prefix, created_at, last_used_at, revoked_at""",
                  {"o": p.org_id, "p": str(body.project_id), "n": body.name, "h": hash_token(token), "x": token[:10]})
    return ApiTokenOut(**row, token=token)


@router.delete("/api-tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_token(token_id: str, p: Principal = Depends(require_user)) -> None:
    with tenant_tx(p.org_id) as conn:
        execute(conn, "UPDATE api_tokens SET revoked_at = now() WHERE token_id = :t AND revoked_at IS NULL", {"t": token_id})
