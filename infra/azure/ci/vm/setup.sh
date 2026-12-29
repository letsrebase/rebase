#!/bin/bash
# First boot: GitHub's runner, one Unix user per owner, one directory and unit per slot.
set -euo pipefail
. /etc/gha-runner/pool.env

systemctl disable --now ssh.socket ssh.service

curl -fsSL --retry 5 -o /opt/actions-runner.tar.gz \
  "https://github.com/actions/runner/releases/download/v$RUNNER_VERSION/actions-runner-linux-x64-$RUNNER_VERSION.tar.gz"
echo "$RUNNER_SHA256  /opt/actions-runner.tar.gz" | sha256sum -c

systemctl daemon-reload
systemctl enable --now gha-imds-block.service gha-prune.timer

for env in /etc/gha-runner/owners/*.env; do
  owner=$(basename "$env" .env)
  . "$env"
  useradd -m -s /bin/bash -G docker "$owner"
  echo "$owner ALL=(ALL) NOPASSWD:ALL" >"/etc/sudoers.d/gha-$owner"
  for slot in $(seq "$SLOTS"); do
    dir=/home/$owner/runner-$slot
    runuser -u "$owner" -- mkdir "$dir"
    runuser -u "$owner" -- tar -xzf /opt/actions-runner.tar.gz -C "$dir"
    [ -n "${libraries:-}" ] || "$dir/bin/installdependencies.sh"
    libraries=installed
    systemctl enable --now --no-block "gha-runner-$owner@$slot.service"
  done
done
