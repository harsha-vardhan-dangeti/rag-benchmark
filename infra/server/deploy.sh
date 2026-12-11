#!/bin/bash
# Deploys one backend image on this server:  deploy.sh <ecr-image-uri>
# GitHub Actions runs it through SSM Run Command after pushing the image.
set -euo pipefail
cd "$(dirname "$0")"
source ./server.env
IMAGE="$1"

# Settings live in SSM Parameter Store under /<project>/ (secrets as SecureString). Write them to .env.
aws ssm get-parameters-by-path --region "$AWS_REGION" --path "/$PROJECT/" --with-decryption \
  --query 'Parameters[].[Name,Value]' --output text \
  | while IFS=$'\t' read -r name value; do echo "${name##*/}=$value"; done > .env.new
chmod 600 .env.new && mv .env.new .env
POSTGRES_PASSWORD=$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2-)
{ echo "IMAGE=$IMAGE"; echo "AWS_REGION=$AWS_REGION"; echo "LOG_GROUP=$LOG_GROUP"; echo "POSTGRES_PASSWORD=$POSTGRES_PASSWORD"; } > compose.env
chmod 600 compose.env

aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "${IMAGE%%/*}"

dc() { docker compose --env-file compose.env -f compose.yml "$@"; }
dc pull
dc up -d --wait db redis
dc run --rm --no-deps api python -m app.migrate   # schema first, so the new code never meets an old schema
dc up -d --remove-orphans
docker image prune -af --filter "until=72h" >/dev/null

# Wait for the API to answer before calling the deploy done.
for _ in $(seq 1 60); do
  if curl -fs http://localhost/health >/dev/null; then echo "deployed $IMAGE"; exit 0; fi
  sleep 2
done
echo "the API did not become healthy" >&2
dc logs --tail 50 api >&2
exit 1
