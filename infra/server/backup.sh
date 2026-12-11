#!/bin/bash
# Dumps the database to S3:  s3://<backup bucket>/postgres/<UTC date>.dump  (pg_dump custom format).
# Run nightly by the <project>-backup systemd timer; safe to run by hand. S3 expires old dumps.
# Restore: see "Restore the database" in docs/deployment.md.
set -euo pipefail
cd "$(dirname "$0")"
source ./server.env
key="postgres/$(date -u +%Y-%m-%dT%H%M).dump"
tmp=$(mktemp /data/backup.XXXXXX)
trap 'rm -f "$tmp"' EXIT
# Dump to a file first, so a failed dump never uploads a partial backup.
docker compose --env-file compose.env -f compose.yml exec -T db \
  pg_dump -U ragbench_admin -d ragbench --format=custom > "$tmp"
aws s3 cp "$tmp" "s3://$BACKUP_BUCKET/$key" --region "$AWS_REGION" --sse AES256 --only-show-errors
echo "backed up to s3://$BACKUP_BUCKET/$key"
