# API and workers share one image; docker-compose picks the command.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    HF_HUB_DISABLE_IMPLICIT_TOKEN=1

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv

# The app resolves REPO_ROOT two levels above app/config.py, so the code lives in /srv/backend.
WORKDIR /srv/backend

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY migrations ./migrations
COPY scripts ./scripts
RUN uv sync --frozen --no-dev

# The Kubernetes example project (POST /demo) reads REPO_ROOT/data, which is /srv/data here. data/ sits outside
# this build context, so it comes in as a named context: docker build --build-context data=data backend
COPY --from=data k8s-docs /srv/data/k8s-docs
COPY --from=data k8s_testset.json /srv/data/k8s_testset.json

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app /data
USER app

EXPOSE 8100
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
