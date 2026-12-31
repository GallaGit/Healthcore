#!/bin/bash
# EC2 user data for the HealthCore demo instance (Amazon Linux 2023, t3.micro).
# Paste it in "Advanced details -> User data" when launching the instance.
# Installs Docker, makes sure the SSM agent runs, adds 1 GB swap (1 GB RAM is
# tight) and prepares /etc/healthcore. It does NOT deploy the app: the first
# deploy comes from GitHub Actions through SSM.
set -euxo pipefail

dnf update -y
dnf install -y docker
systemctl enable --now docker

# SSM agent is preinstalled on Amazon Linux 2023; keep it enabled.
systemctl enable --now amazon-ssm-agent || true

# AWS CLI v2 is preinstalled on Amazon Linux 2023.
aws --version

# 1 GB swap file, persisted across reboots.
if ! swapon --show | grep -q /swapfile; then
  dd if=/dev/zero of=/swapfile bs=1M count=1024
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

install -d -m 700 -o root -g root /etc/healthcore
echo "healthcore user-data done" > /var/log/healthcore-user-data.done
