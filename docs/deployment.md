# Deployment

Two things get deployed: the **website** (static: landing page plus the web app) and the **backend** (API,
worker, Postgres with pgvector, Redis). The production target is AWS, defined in Terraform under
[`infra/`](../infra) and deployed by [`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml) on every
push to `main`. Locally, everything runs on your machine (see [Setup](setup.md)).

- [The AWS architecture](#the-aws-architecture)
- [What it costs](#what-it-costs)
- [First-time setup](#first-time-setup)
- [How a deploy works](#how-a-deploy-works)
- [Running it](#running-it)
- [The website build](#the-website-build)
- [The backend locally with Docker Compose](#the-backend-locally-with-docker-compose)
- [Moving off Vercel](#moving-off-vercel)
- [Environment variables](#environment-variables)

## The AWS architecture

```mermaid
flowchart LR
    browser(["Browser"]) -->|HTTPS| cf["CloudFront<br/>xxxx.cloudfront.net"]
    ci(["GitHub check<br/>(rag-gate)"]) -->|"HTTPS /api"| cf
    browser -->|"sign in, sign up"| cog["Cognito<br/>user pool"]
    cf -->|"/* via Origin Access Control"| site[("S3: site bucket")]
    cf -->|"/api/* over HTTP,<br/>CloudFront IPs only"| ec2
    subgraph vpc["VPC 10.20.0.0/16"]
        subgraph pub["Public subnet"]
            ec2["EC2 t4g.medium<br/>Docker Compose:<br/>api, worker, redis"]
        end
        subgraph priv["Private subnets"]
            rds[("RDS PostgreSQL 17<br/>pgvector")]
        end
    end
    ec2 -->|"5432, from the app<br/>security group only"| rds
    ec2 -->|"instance role"| docs[("S3: documents")]
    ec2 -->|"instance role"| ssm["SSM Parameter Store<br/>settings and secrets"]
    ec2 --> logs["CloudWatch Logs"]
    ec2 -.->|"verifies ID tokens<br/>with the pool's JWKS"| cog
```

| Piece | AWS service | Terraform file | Notes |
|---|---|---|---|
| Site and API address | CloudFront | [`cdn.tf`](../infra/cdn.tf) | One `*.cloudfront.net` address with HTTPS. `/api/*` goes to EC2 uncached; [`api-prefix.js`](../infra/functions/api-prefix.js) drops `/api`. Everything else comes from S3; [`site-router.js`](../infra/functions/site-router.js) maps the app's routes to `app.html`. Same origin, so no CORS. |
| Website files | S3 (private) | [`storage.tf`](../infra/storage.tf) | Only CloudFront can read it, through Origin Access Control. |
| API, worker, Redis | One EC2 server (Graviton, Amazon Linux 2023) | [`compute.tf`](../infra/compute.tf) | Docker Compose with [`server/compose.yml`](../infra/server/compose.yml). Port 80 is open only to CloudFront's managed prefix list. No SSH: shell access is through Session Manager. IMDSv2 only. |
| Database | RDS PostgreSQL 17 | [`database.tf`](../infra/database.tf) | Private subnets, encrypted, 7 days of automatic backups, deletion protection. |
| Uploaded documents | S3 (private, encrypted) | [`storage.tf`](../infra/storage.tf) | The server reads and writes it through its instance role; no keys. |
| Sign-in | Cognito user pool | [`auth.tf`](../infra/auth.tf) | Email and password, email confirmed with a code. The API checks the ID token (`backend/app/auth.py`). |
| Settings and secrets | SSM Parameter Store | [`settings.tf`](../infra/settings.tf) | Database URLs and `APP_SECRET` are SecureString. |
| Container images | ECR | [`storage.tf`](../infra/storage.tf) | Tagged with the git commit, scanned on push, last 10 kept. |
| Permissions | IAM | [`iam.tf`](../infra/iam.tf) | A least-privilege role for the server, and one for GitHub Actions through OIDC (only pushes to `main`). |
| Network | VPC, subnets, security groups | [`network.tf`](../infra/network.tf) | No NAT gateway: the server uses its public IP for outbound traffic, and the database needs none. |
| Logs | CloudWatch Logs | [`compute.tf`](../infra/compute.tf) | Group `/ragbench/app`, kept 14 days. Docker's `awslogs` driver sends each container's output. |
| Spending alerts | AWS Budgets | [`budget.tf`](../infra/budget.tf) | Emails at 80% of the monthly budget, and when the month is forecast to pass it. |

**Choices made to keep the bill small**, and what they cost:

- **One server instead of ECS Fargate with a load balancer.** No load balancer (a fixed monthly charge) and no
  NAT gateway. The cost: a server restart is a few minutes of downtime, and it does not scale out.
- **Redis in Docker instead of ElastiCache.** The queue holds only job ids; losing it during a restart loses only
  queued jobs, which show as stuck and can be re-run.
- **CloudFront's own certificate instead of a domain.** No Route 53 or certificate needed. A custom domain is an
  ACM certificate (in `us-east-1`) and an `aliases` entry away.
- **CloudFront talks to the server over HTTP.** Only CloudFront's IP ranges can reach port 80, but that leg is
  not encrypted. Putting a certificate on the server (or using a domain and HTTPS to the origin) closes it.

## What it costs

These are rough estimates for light use, not AWS quotes. Check the [AWS pricing calculator](https://calculator.aws/)
for your region.

| Item | Roughly per month |
|---|---|
| EC2 t4g.medium, on all month, plus 30 GB of disk | $20–30 |
| RDS db.t4g.micro with 20 GB | $15–20 |
| The server's public IPv4 address | about $4 |
| CloudFront, S3, ECR, Parameter Store, CloudWatch, Cognito at this scale | a few dollars or less |

New accounts get starting credits that cover this for a while. To spend less:

- **Stop the server and the database** when no one is using the app (EC2 console, or
  `aws ec2 stop-instances` / `aws rds stop-db-instance`). Stopped, you pay only for disks and the IP address. A
  stopped RDS database starts itself again after 7 days.
- Run Postgres on the server instead of RDS (removes the RDS line, loses managed backups).

## First-time setup

You need an AWS account, and on your machine the AWS CLI and Terraform (`brew install awscli
hashicorp/tap/terraform`).

```mermaid
flowchart TD
    A["1. Sign the CLI in to AWS"] --> B["2. terraform.tfvars:<br/>your alert email"]
    B --> C["3. terraform init, plan, apply<br/>(about 15 minutes, mostly RDS)"]
    C --> D["4. GitHub repository variables<br/>from terraform output"]
    D --> E["5. Run the Deploy to AWS workflow"]
    E --> F["6. Open site_url, create an account"]
```

1. **Sign the CLI in.** Don't use the root user's keys. Create an admin user in IAM Identity Center and run
   `aws configure sso`, or create an IAM user with `AdministratorAccess` for Terraform and run `aws configure`.
   Check with `aws sts get-caller-identity`.
2. **Variables.** `cp infra/terraform.tfvars.example infra/terraform.tfvars` and set `alert_email`. The region
   defaults to `ap-south-1` (Mumbai).
3. **Create everything:**

   ```bash
   cd infra
   terraform init
   terraform plan      # read what it will create
   terraform apply
   ```

   Terraform keeps its state in `infra/terraform.tfstate`. It contains the database passwords, so it is
   git-ignored: keep it safe and don't delete it, or Terraform loses track of what it created. To share it,
   move it to an S3 backend (a `backend "s3"` block in `versions.tf`).
4. **Connect GitHub.** `terraform output github_variables` prints seven values. Add each one under the
   repository's Settings → Secrets and variables → Actions → **Variables** (they are not secret: AWS trusts
   GitHub through OIDC, not keys).
5. **Deploy.** In GitHub, Actions → Deploy to AWS → Run workflow (or push to `main`). The backend job builds
   the image on an arm64 runner, pushes it to ECR and runs `deploy.sh` on the server. The site job uploads the
   build to S3 and clears CloudFront's cache.
6. **Use it.** Open `terraform output site_url`, create an account (Cognito emails a code), and you get your own
   team. Add an OpenAI key in Settings if you want LLM answers and grading.

For the GitHub check in another repository, use `terraform output api_url` as its `api-url`.

## How a deploy works

```mermaid
sequenceDiagram
    participant GH as GitHub Actions
    participant STS as AWS STS
    participant ECR
    participant SSM as SSM Run Command
    participant EC2 as EC2 server
    participant S3 as S3 site bucket
    participant CF as CloudFront
    GH->>STS: OIDC token for repo main
    STS-->>GH: temporary credentials (ragbench-github-deploy)
    par backend job
        GH->>ECR: docker push ragbench-backend:<commit>
        GH->>SSM: send-command deploy.sh <image>
        SSM->>EC2: run /opt/ragbench/deploy.sh
        EC2->>EC2: settings from Parameter Store into .env
        EC2->>ECR: docker compose pull
        EC2->>EC2: python -m app.migrate, then compose up -d
        EC2-->>GH: /health answered, Success
    and site job
        GH->>GH: build-site.sh with VITE_API_URL=/api
        GH->>S3: s3 sync (assets cached a year, HTML no-cache)
        GH->>CF: invalidate /*
    end
```

- Migrations run before the new containers start, so new code never meets an old schema. On first deploy,
  migrations also give the `rag_app` role the password from `DATABASE_URL` (replacing the placeholder in
  `001_init.sql`).
- The workflow skips both jobs until `AWS_ROLE_ARN` is set, so pushes before setup don't fail.
- To roll back, re-run an earlier successful run of the workflow, or run `deploy.sh` with an older image tag
  (the last 10 are kept).

## Running it

| Task | How |
|---|---|
| Open a shell on the server | `aws ssm start-session --target $(terraform -chdir=infra output -raw instance_id)` (needs the Session Manager plugin for the CLI) |
| See logs | CloudWatch → Log groups → `/ragbench/app`, one stream per container, or `aws logs tail /ragbench/app --follow` |
| Restart the app | In a session: `cd /opt/ragbench && sudo docker compose --env-file compose.env restart` |
| Change a setting | Edit it in `infra/settings.tf` and `terraform apply` (or in Parameter Store), then re-run the deploy |
| Restore the database | RDS → Automated backups → restore to a point in time (makes a new instance; point `DATABASE_URL` at it) |
| Upgrade Amazon Linux | The AMI is pinned after creation (`ignore_changes`); `terraform apply -replace=aws_instance.app` builds a fresh server, then re-run the deploy |
| Tear everything down | Set `db_deletion_protection = false`, `terraform apply`, then `terraform destroy`. RDS leaves a final snapshot, and the documents bucket must be empty first. |

The server keeps the downloaded models and Redis's data on Docker volumes, so restarts don't re-download.

## The website build

[`scripts/build-site.sh`](../scripts/build-site.sh) builds one static folder, `site/`:

```mermaid
flowchart TD
    A["npm --prefix web ci"] --> B["scripts/build-site.sh"]
    B --> C["npm --prefix web run build<br/>(tsc -b, vite build → web/dist)"]
    C --> D["copy web/dist → site/"]
    D --> E["rename site/index.html → site/app.html"]
    E --> F["copy landing/index.html and favicon.svg → site/"]
    F --> G["rewrite http://localhost:5180 links<br/>in the landing page to /projects"]
    G --> H["upload site/ to S3"]
```

| Path | Served file |
|---|---|
| `/` and any other path without a file extension | `index.html`: the landing page |
| `/projects`, `/projects/*`, `/settings`, `/login` | `app.html`: the web app |
| `/assets/*`, `/favicon.svg` | Static files from the build |
| `/api/*` | The API on EC2 |

When you add a top-level route to the web app, add it to `APP_ROUTES` in
[`site-router.js`](../infra/functions/site-router.js) and `terraform apply`, or a refresh on that page shows the
landing page.

To try the production build locally:

```bash
sh scripts/build-site.sh
python3 -m http.server 8090 --directory site    # then open http://localhost:8090/app.html
```

## The backend locally with Docker Compose

[`docker-compose.yml`](../docker-compose.yml) has two levels:

```bash
docker compose up -d --wait db redis       # data services only (what make db runs)
docker compose --profile app up -d --build # plus api, ingest-worker and eval-worker (make up)
```

```mermaid
flowchart TB
    subgraph compose["Compose project"]
        db[("db<br/>pgvector/pgvector:pg17<br/>host :55432")]
        redis[("redis<br/>redis:7-alpine<br/>host :56379")]
        api["api (profile app)<br/>python -m app.migrate,<br/>then uvicorn :8100"]
        iw["ingest-worker (profile app)<br/>app.workers.run ingest"]
        ew["eval-worker (profile app)<br/>app.workers.run eval"]
        pgdata[("volume pgdata")]
        appdata[("volume appdata<br/>/data/storage<br/>/data/models")]
    end
    api --> db
    api --> redis
    iw --> db
    ew --> db
    redis --> iw
    redis --> ew
    db --- pgdata
    api --- appdata
    iw --- appdata
    ew --- appdata
```

- One image (`backend/Dockerfile`, Python 3.12 slim with uv) serves all three app containers; the `command` picks
  the role. It runs as an unprivileged user.
- The api container applies migrations before starting, so a fresh database is ready on the first `up`.
- All three share the `appdata` volume: uploads written by the API are read by the ingest worker, and downloaded
  models are cached once.
- `.env` is passed to every app container; the compose file overrides the database, Redis and storage paths so
  they point inside the compose network.
- Scale evaluation by running more eval workers: `docker compose --profile app up -d --scale eval-worker=3`.
  Batches are independent jobs, so they spread across workers.

## Moving off Vercel

Until the AWS site is live, the Vercel project keeps deploying the old static site on each push
(`vercel.json`, `.vercelignore`). Once `site_url` works:

1. In the Vercel dashboard, disconnect the Git repository or delete the project.
2. Delete `vercel.json`, `.vercelignore` and the `.vercel/` folder from the repository.

## Environment variables

On AWS the backend's values live in SSM Parameter Store under `/ragbench/` ([`infra/settings.tf`](../infra/settings.tf));
`deploy.sh` writes them to the server's `.env` on every deploy.

### Backend (`.env` in the repository root)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://rag_app:rag_app@localhost:55432/ragbench` | App role, subject to row-level security |
| `ADMIN_DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:55432/ragbench` | Owner role: migrations and auth lookups |
| `REDIS_URL` | `redis://localhost:56379/0` | Job queues |
| `AUTH_MODE` | `dev` | `dev` (no sign-in) or `cognito` |
| `AWS_REGION` | `ap-south-1` | Region of the Cognito user pool and the S3 bucket |
| `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` | empty | The pool and web client whose ID tokens are accepted (`AUTH_MODE=cognito`) |
| `DEV_USER_ID`, `DEV_USER_EMAIL` | `dev-user`, `dev@localhost` | The dev-mode identity |
| `APP_SECRET` | a public development value | Encrypts BYO keys; must be 32+ random characters outside dev |
| `STORAGE_BACKEND` | `local` | `local` (disk) or `s3` |
| `STORAGE_DIR` | `.data/storage` | Local uploads |
| `S3_BUCKET` | empty | The documents bucket (`STORAGE_BACKEND=s3`). Credentials come from the instance role, or `AWS_PROFILE` locally. |
| `MODEL_CACHE_DIR` | `.data/models` | fastembed, FlashRank and tiktoken caches |
| `OPENAI_API_KEY` | empty | Server-wide key; empty means offline mode unless an org saves its own |
| `OPENAI_BASE_URL` | empty | An OpenAI-compatible endpoint |
| `DEFAULT_EMBEDDING_MODEL`, `DEFAULT_ANSWER_MODEL`, `DEFAULT_JUDGE_MODEL` | empty | `provider:name` overrides |
| `JUDGE_BACKEND` | `builtin` | `builtin` or `ragas` (needs `uv sync --extra ragas`) |
| `USD_TO_INR` | `84` | Cost display |
| `DEFAULT_TOKEN_BUDGET` | `2000000` | Fallback run budget |
| `CORS_ORIGINS` | `http://localhost:5180,http://127.0.0.1:5180` | Comma-separated allowed origins |
| `INLINE_JOBS` | `false` | Run jobs in-process instead of Redis (tests, scripts) |

### Web app (`web/.env.local`, or the deploy workflow)

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_URL` | `http://localhost:8100` | API base URL, baked into the build. `/api` on AWS. |
| `VITE_COGNITO_REGION`, `VITE_COGNITO_CLIENT_ID` | empty | Turn on sign-in with Cognito. Empty means dev mode. |
