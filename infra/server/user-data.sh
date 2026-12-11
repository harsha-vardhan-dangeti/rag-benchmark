#!/bin/bash
# First boot of the EC2 server (rendered by Terraform). Mounts the data disk, installs Docker and the deploy
# files, and schedules the nightly database backup. The first deploy from GitHub Actions starts the app.
set -euxo pipefail

# --- Data disk: Postgres, Redis and the model cache. Formatted only the first time it is seen empty. ---
DISK=/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_${data_volume_id}
for _ in $(seq 1 60); do [ -e "$DISK" ] && break; sleep 5; done   # Terraform attaches it just after launch
if ! blkid "$DISK"; then mkfs.xfs "$DISK"; fi
mkdir -p /data
UUID=$(blkid -s UUID -o value "$DISK")
grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /data xfs defaults,nofail 0 2" >> /etc/fstab
mount -a
mkdir -p /data/postgres /data/redis /data/app
chown 10001:10001 /data/app   # the app image runs as uid 10001

# --- Docker and the Compose v2 plugin (not packaged for Amazon Linux 2023). ---
dnf install -y docker
systemctl enable --now docker
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-aarch64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

# --- Swap: room for the worker to load its models on a 2 GB server. ---
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=2048
  chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# --- Deploy files. ---
mkdir -p /opt/${project}
echo '${compose_b64}' | base64 -d > /opt/${project}/compose.yml
echo '${deploy_b64}' | base64 -d > /opt/${project}/deploy.sh
echo '${backup_b64}' | base64 -d > /opt/${project}/backup.sh
chmod 700 /opt/${project}/deploy.sh /opt/${project}/backup.sh
cat > /opt/${project}/server.env <<CONF
AWS_REGION=${region}
PROJECT=${project}
LOG_GROUP=${log_group}
BACKUP_BUCKET=${backup_bucket}
CONF

# --- Nightly database dump to S3 at 19:00 UTC (00:30 in India). ---
cat > /etc/systemd/system/${project}-backup.service <<UNIT
[Unit]
Description=Dump the ${project} database to S3
[Service]
Type=oneshot
ExecStart=/opt/${project}/backup.sh
UNIT
cat > /etc/systemd/system/${project}-backup.timer <<UNIT
[Unit]
Description=Nightly ${project} database backup
[Timer]
OnCalendar=*-*-* 19:00:00 UTC
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now ${project}-backup.timer
