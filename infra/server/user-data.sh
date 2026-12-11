#!/bin/bash
# First boot of the EC2 server (rendered by Terraform). Installs Docker and the deploy files; the first
# deploy from GitHub Actions starts the app.
set -euxo pipefail

dnf install -y docker
systemctl enable --now docker

# Docker Compose v2 plugin (not packaged for Amazon Linux 2023).
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-aarch64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

# Swap gives the worker room while it loads models on a 4 GB server.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=2048
  chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

mkdir -p /opt/${project}
echo '${compose_b64}' | base64 -d > /opt/${project}/compose.yml
echo '${deploy_b64}' | base64 -d > /opt/${project}/deploy.sh
chmod 700 /opt/${project}/deploy.sh
cat > /opt/${project}/server.env <<CONF
AWS_REGION=${region}
PROJECT=${project}
LOG_GROUP=${log_group}
CONF
