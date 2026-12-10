# Auth and security

Three questions decide what a request may touch: who is calling, which org they act for, and, for CI tokens,
which project. The database enforces the org boundary itself, so a bug in a route cannot leak another team's
data.

- [Who is calling](#who-is-calling)
- [Tenant isolation](#tenant-isolation)
- [API tokens for CI](#api-tokens-for-ci)
- [Bring-your-own OpenAI keys](#bring-your-own-openai-keys)
- [What leaves the machine](#what-leaves-the-machine)
- [Production checklist](#production-checklist)

## Who is calling

`backend/app/auth.py: get_principal()` runs on every request (as a FastAPI dependency) and returns a `Principal`
with `org_id`, `user_id`, `role`, `kind` (`user` or `token`) and, for tokens, `project_id`.

```mermaid
flowchart TD
    A["Request"] --> B{"Authorization:<br/>Bearer rbk_…?"}
    B -->|yes| C["admin_tx: look up sha256(token)<br/>in api_tokens, not revoked;<br/>set last_used_at"]
    C -->|found| T["Principal kind=token<br/>org_id, project_id"]
    C -->|not found| E401a["401 Unknown or revoked API token"]
    B -->|no| D{"AUTH_MODE"}
    D -->|dev| DEV["Dev user (DEV_USER_ID)<br/>_ensure_membership"]
    D -->|supabase| F{"Bearer JWT?"}
    F -->|no| E401b["401 Sign in required"]
    F -->|yes| G{"JWT alg"}
    G -->|HS256| H["Verify with SUPABASE_JWT_SECRET"]
    G -->|"RS256 / ES256"| I["Verify with JWKS from<br/>SUPABASE_URL/auth/v1/.well-known/jwks.json"]
    H --> J["claims.sub, claims.email"]
    I --> J
    J --> K["_ensure_membership"]
    DEV --> M["Principal kind=user"]
    K --> M
    K -.->|"X-Org-Id given and<br/>not a member"| E403["403"]
```

`_ensure_membership` uses `X-Org-Id` when given (and checks membership), otherwise the user's oldest membership.
A user with no membership gets a new personal org named "<name>'s team", with themselves as `owner`. JWTs must
have audience `authenticated`.

`require_user` wraps `get_principal` for endpoints CI tokens must never call: `/settings/*`, `POST /projects` and
`DELETE /projects/{id}`.

## Tenant isolation

Every tenant table has `org_id`, and row-level security is **enabled and forced** with one policy:

```sql
CREATE POLICY org_isolation ON <table>
  USING (org_id = current_org()) WITH CHECK (org_id = current_org());
-- current_org() = nullif(current_setting('app.org_id', true), '')::uuid
```

The API and workers connect as `rag_app`, a role that is not the table owner and has `NOBYPASSRLS`. Each
transaction sets the org first:

```mermaid
sequenceDiagram
    participant R as Route or worker
    participant D as db.py tenant_tx(org_id)
    participant PG as Postgres (as rag_app)

    R->>D: with tenant_tx(p.org_id) as conn
    D->>PG: BEGIN
    D->>PG: SELECT set_config('app.org_id', org_id, true)
    D->>PG: SET LOCAL hnsw.iterative_scan = strict_order
    R->>PG: SELECT * FROM projects
    PG-->>R: only rows where org_id = app.org_id
    R->>PG: INSERT INTO runs (org_id = another org)
    PG-->>R: error: violates row-level security policy
    D->>PG: COMMIT (the setting ends with the transaction)
```

Consequences you can rely on:

- A query with no org set sees nothing, because `current_org()` is `NULL`.
- Another org's row looks exactly like a missing row, so routes answer 404 rather than 403.
- Inserting or moving a row into another org fails in the database.

`tests/test_tenant_isolation.py` checks all three: reads, updates and deletes, inserts, and no org context.

Only two places use the admin connection (the database owner, which bypasses row-level security):

| Where | Why |
|---|---|
| `migrate.py` | Creating tables, roles and policies. |
| `auth.py` | Finding the caller's org from a user id or a token hash, before any org is known. `/me` also reads the org's name this way. |

Do not add more admin queries. If a new lookup seems to need one, it almost always belongs inside `tenant_tx`.

**Project scope inside an org.** Row-level security stops at the org. API tokens are additionally limited to one
project by `Principal.check_project`, called from `get_project` and `get_owned` in `api/common.py`. New routes must
load parents through those helpers.

## API tokens for CI

```mermaid
sequenceDiagram
    participant U as Person (Settings page)
    participant A as API
    participant DB as Postgres
    participant GH as GitHub secret
    participant CI as rag-gate action

    U->>A: POST /settings/api-tokens {project_id, name}
    A->>A: token = "rbk_" + token_urlsafe(32)
    A->>DB: INSERT api_tokens (sha256(token), prefix)
    A-->>U: the full token, shown once
    U->>GH: save as RAG_BENCHMARK_TOKEN
    CI->>A: Authorization: Bearer rbk_…
    A->>DB: find by sha256, revoked_at IS NULL
    A-->>CI: acts only inside that project
    U->>A: DELETE /settings/api-tokens/{id}
    A->>DB: revoked_at = now()
```

The raw token is never stored. Settings shows only the prefix and when it was last used.

## Bring-your-own OpenAI keys

An org can save its own OpenAI key in Settings, so its usage is billed to it and not to the server's key.

- `keys.py` encrypts it with Fernet. The key is derived as `sha256(APP_SECRET)`.
- Only the ciphertext and a hint such as `sk-…a1b2` are stored, in `org_secrets`.
- Workers decrypt it per job (`llm_for_org`). It is never returned by the API or logged.
- The org's key takes priority over `OPENAI_API_KEY` on the server.

Changing `APP_SECRET` makes stored keys unreadable, so orgs must save their keys again. Outside dev mode the API
refuses to start unless `APP_SECRET` is set to at least 32 characters and is not the public default.

## What leaves the machine

| Destination | When | What is sent |
|---|---|---|
| OpenAI | Only with a key | Passages to embed; questions with retrieved passages to answer; questions, answers, passages and reference answers to the judge; passages for drafting |
| Hugging Face | The first time each local model is used | A download request; no data. `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` stops a stale `HF_TOKEN` being sent |
| GitHub | When a public folder is linked | Requests for the tree and the raw files |
| Supabase | Supabase mode only | Sign-in (browser), JWKS fetch (API); uploads with `STORAGE_BACKEND=supabase` |

In offline mode nothing is sent anywhere after the models are cached in `.data/models`.

## Production checklist

- `AUTH_MODE=supabase`, with `SUPABASE_URL` (and `SUPABASE_JWT_SECRET` only for HS256 projects).
- `APP_SECRET` set to a random string of 32 or more characters, kept in a secret store.
- Change the `rag_app` password from the migration's default and put it in `DATABASE_URL`. Keep
  `ADMIN_DATABASE_URL` away from anything but the API and migrations.
- `CORS_ORIGINS` lists only the real web app origins.
- `STORAGE_BACKEND=supabase` (or another durable store) so uploads survive a redeploy.
- Serve the API over HTTPS. CI tokens and JWTs are bearer credentials.
