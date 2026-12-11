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
    cf -->|"/api/*, HTTP,<br/>CloudFront IPs only"| ec2
    subgraph vpc["VPC 10.20.0.0/16, one public subnet"]
        ec2["EC2 t4g.small<br/>Docker Compose:<br/>api, worker, Postgres, Redis"]
        vol[("EBS data disk /data<br/>Postgres, Redis, models")]
        ec2 --- vol
    end
    ec2 -->|"instance role"| docs[("S3: documents")]
    ec2 -->|"nightly pg_dump"| bk[("S3: backups<br/>kept 14 days")]
    ec2 -->|"instance role"| ssm["SSM Parameter Store<br/>settings and secrets"]
    ec2 --> logs["CloudWatch Logs"]
    ec2 -.->|"verifies ID tokens<br/>with the pool's JWKS"| cog
```

| Piece | AWS service | Terraform file | Notes |
|---|---|---|---|
| Site and API address | CloudFront | [`cdn.tf`](../infra/cdn.tf) | One `*.cloudfront.net` address with HTTPS. `/api/*` goes to EC2 uncached; [`api-prefix.js`](../infra/functions/api-prefix.js) drops `/api`. Everything else comes from S3; [`site-router.js`](../infra/functions/site-router.js) maps the app's routes to `app.html`. Same origin, so no CORS. |
| Website files | S3 (private) | [`storage.tf`](../infra/storage.tf) | Only CloudFront can read it, through Origin Access Control. |
| API, worker, Postgres, Redis | One EC2 server (Graviton t4g.small, Amazon Linux 2023) | [`compute.tf`](../infra/compute.tf) | Docker Compose with [`server/compose.yml`](../infra/server/compose.yml). Port 80 is open only to CloudFront's managed prefix list. No SSH: shell access is through Session Manager. IMDSv2 only. 2 GB of memory plus 2 GB of swap. |
| Database | Postgres 17 with pgvector, in Docker | [`server/compose.yml`](../infra/server/compose.yml) | Reachable only on the server's Docker network. Its files are on a separate encrypted EBS volume that outlives the server. |
| Database backups | S3 + a systemd timer | [`server/backup.sh`](../infra/server/backup.sh) | `pg_dump` every night at 19:00 UTC to the backups bucket; S3 deletes dumps after 14 days. |
| Uploaded documents | S3 (private, encrypted) | [`storage.tf`](../infra/storage.tf) | The server reads and writes it through its instance role; no keys. |
| Sign-in | Cognito user pool | [`auth.tf`](../infra/auth.tf) | Email and password, email confirmed with a code. The API checks the ID token (`backend/app/auth.py`). |
| Settings and secrets | SSM Parameter Store | [`settings.tf`](../infra/settings.tf) | Database URLs, the Postgres password and `APP_SECRET` are SecureString. |
| Container images | ECR | [`storage.tf`](../infra/storage.tf) | Tagged with the git commit, scanned on push, last 10 kept. |
| Permissions | IAM | [`iam.tf`](../infra/iam.tf) | A least-privilege role for the server, and one for GitHub Actions through OIDC (only pushes to `main`). |
| Network | VPC, one public subnet, a security group | [`network.tf`](../infra/network.tf) | No NAT gateway and no private subnet: nothing else needs one. |
| Logs | CloudWatch Logs | [`compute.tf`](../infra/compute.tf) | Group `/ragbench/app`, kept 14 days. Docker's `awslogs` driver sends each container's output. |
| Spending alerts | AWS Budgets | [`budget.tf`](../infra/budget.tf) | Emails at 80% of the monthly budget, and when the month is forecast to pass it. Counts spending before credits, so it works on a free-plan account. |

**Choices made to keep the bill small**, and what they cost:

- **Postgres on the server instead of RDS.** RDS would add about $20 a month. In exchange you run the database
  yourself: backups are the nightly dumps (up to a day of data can be lost), there is no point-in-time restore,
  and upgrades are yours. Moving to RDS later means adding an `aws_db_instance`, restoring a dump into it and
  changing `DATABASE_URL`.
- **One small server instead of ECS Fargate with a load balancer.** No load balancer (a fixed monthly charge) and
  no NAT gateway. A server restart is a few minutes of downtime, and it does not scale out. On 2 GB, the worker
  embeds 16 passages and reranks 5 at a time to stay near 1.1 GB at its peak (`app/llm/adapter.py`,
  `app/rag/retrieval.py`).
- **Redis in Docker instead of ElastiCache.** The queue holds only job ids, kept on the data disk.
- **CloudFront's own certificate instead of a domain.** No Route 53 or certificate needed. A custom domain is an
  ACM certificate (in `us-east-1`) and an `aliases` entry away.
- **CloudFront talks to the server over HTTP.** Only CloudFront's IP ranges can reach port 80, but that leg is
  not encrypted. Putting a certificate on the server (or using a domain and HTTPS to the origin) closes it.

## What it costs

On-demand prices for Sydney (ap-southeast-2), from the AWS Pricing API in December 2026:

| Item | Price | Per month, always on |
|---|---|---|
| EC2 t4g.small | $0.0212 an hour | about $15.50 |
| The server's public IPv4 address | $0.005 an hour | about $3.65 |
| EBS gp3: 20 GB system disk + 10 GB data disk | | about $3 (estimate) |
| CloudFront, S3, ECR, Parameter Store, CloudWatch, Cognito at this scale | | a dollar or two (estimate) |
| **Total** | | **about $22–24** |

To spend less, stop the server when no one is using it (`aws ec2 stop-instances`). Stopped, you pay for the disks
and the IP address, about $7 a month. The data disk keeps the database. Start it again with
`aws ec2 start-instances`. Docker restarts the containers by itself.

**Free-plan accounts.** A new account on AWS's free plan has credits instead of the old 12-month free tier, and
may be limited to its home region: every other region refuses EC2, Cognito and the rest. Find yours by
checking which region `aws ec2 describe-vpcs --region <region>` works in, and set `region` in
`terraform.tfvars`. `aws freetier get-account-plan-state --region us-east-1` shows the credits left and when the
plan ends.

## First-time setup

You need an AWS account, and on your machine the AWS CLI and Terraform (`brew install awscli
hashicorp/tap/terraform`).

```mermaid
flowchart TD
    A["1. Sign the CLI in to AWS"] --> B["2. terraform.tfvars:<br/>region and alert email"]
    B --> C["3. terraform init, plan, apply<br/>(about 5 minutes, mostly CloudFront)"]
    C --> D["4. GitHub repository variables<br/>from terraform output"]
    D --> E["5. Run the Deploy to AWS workflow"]
    E --> F["6. Open site_url, create an account"]
```

1. **Sign the CLI in** with short-lived credentials, not stored access keys: `aws login --profile ragbench`
   (AWS CLI 2.32 or later) opens the browser to sign in. Organizations using IAM Identity Center use
   `aws configure sso` instead. Check with `aws sts get-caller-identity --profile ragbench`, and run the
   Terraform commands with `AWS_PROFILE=ragbench`.
2. **Variables.** `cp infra/terraform.tfvars.example infra/terraform.tfvars`, set `alert_email`, and set `region`
   if yours is not `ap-south-1` (Mumbai). A free-plan account must use its home region (see
   [What it costs](#what-it-costs)).
3. **Create everything:**

   ```bash
   cd infra
   terraform init
   terraform plan      # read what it will create
   terraform apply
   ```

   AWS Budgets sends nothing on creation; its first email comes when a threshold is crossed.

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
        EC2->>EC2: start db and redis, python -m app.migrate,<br/>then compose up -d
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
| Back up now | In a session: `sudo /opt/ragbench/backup.sh`. List dumps with `aws s3 ls s3://$(terraform -chdir=infra output -raw backup_bucket)/postgres/` |
| Restore the database | In a session: `aws s3 cp s3://<backup bucket>/postgres/<file>.dump /data/restore.dump`, then `cd /opt/ragbench && sudo docker compose --env-file compose.env stop api worker && sudo docker compose --env-file compose.env exec -T db pg_restore -U ragbench_admin -d ragbench --clean --if-exists < /data/restore.dump && sudo docker compose --env-file compose.env start api worker` |
| Stop it to save money | `aws ec2 stop-instances --instance-ids <instance_id>`; `start-instances` brings it back with its data |
| Upgrade Amazon Linux | The AMI is pinned after creation (`ignore_changes`); `terraform apply -replace=aws_instance.app` builds a fresh server that mounts the same data disk, then re-run the deploy |
| Tear everything down | `terraform destroy`. The documents and backups buckets must be emptied first (`aws s3 rm s3://<bucket> --recursive`). The data disk is deleted too, so take a backup first if you want one. |

Postgres, Redis and the downloaded models live on the data disk at `/data`, so restarts and server replacements
keep them.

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
