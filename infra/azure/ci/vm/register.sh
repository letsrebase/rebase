#!/bin/bash
# Run as root before every job: asks the controller for a one-job runner configuration, proving
# who is asking with a token of the machine's identity. Arguments: owner, slot.
set -euo pipefail
owner=$1 slot=$2
. /etc/gha-runner/pool.env

# The token and the configuration stay off the command line, which every user can read.
bearer() { printf 'header = "Authorization: Bearer %s"\n' "$1"; }

token=$(curl -fsS -H Metadata:true \
  "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fmanagement.azure.com%2F&client_id=$CLIENT_ID" |
  jq -er .access_token)
config=$(curl -fsS --max-time 60 -K <(bearer "$token") -H 'Content-Type: application/json' \
  -d "{\"owner\": \"$owner\"}" "$REGISTER_URL" | jq -er .encoded_jit_config)

cd "/home/$owner/runner-$slot"
rm -f .runner .credentials .credentials_rsaparams
# The previous job's files, the root-owned ones from containers included. Tool downloads stay.
[ ! -d _work ] || find _work -mindepth 1 -maxdepth 1 ! -name _tool -exec rm -rf {} +

# run.sh takes it as `--jitconfig` from this variable. systemd reads the file, as root, for the
# unit's ExecStart alone.
install -d -m 700 /run/gha-runner
(umask 077 && printf 'ACTIONS_RUNNER_INPUT_JITCONFIG=%s\n' "$config" >"/run/gha-runner/$owner-$slot.env")
