#!/bin/bash
# Run as root before every job: a one-job registration, with a token minted from the GitHub App.
# Arguments: owner, slot.
set -euo pipefail
owner=$1 slot=$2
. /etc/gha-runner/pool.env
. "/etc/gha-runner/owners/$owner.env"

# Keys and tokens travel through pipes and the environment, never the command line, which
# every user of the machine can read.
bearer() { printf 'header = "Authorization: Bearer %s"\n' "$1"; }
b64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }

vault_token=$(curl -fsS -H Metadata:true \
  "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fvault.azure.net&client_id=$CLIENT_ID" |
  jq -er .access_token)
now=$(date +%s)
unsigned=$(printf '{"alg":"RS256","typ":"JWT"}' | b64url).$(printf '{"iat":%d,"exp":%d,"iss":"%s"}' $((now - 60)) $((now + 540)) "$APP_ID" | b64url)
signature=$(printf %s "$unsigned" | openssl dgst -sha256 -binary -sign <(
  curl -fsS -K <(bearer "$vault_token") "${VAULT_URI}secrets/$KEY_SECRET?api-version=7.4" | jq -er .value
) | b64url)

github() { curl -fsS -K <(bearer "$1") -H 'Accept: application/vnd.github+json' "${@:2}"; }
jwt=$unsigned.$signature
installation=$(github "$jwt" "https://api.github.com/$API_PATH/installation" | jq -er .id)
token=$(github "$jwt" -X POST "https://api.github.com/app/installations/$installation/access_tokens" | jq -er .token)
registration=$(github "$token" -X POST "https://api.github.com/$API_PATH/actions/runners/registration-token" | jq -er .token)

cd "/home/$owner/runner-$slot"
rm -f .runner .credentials .credentials_rsaparams
# The previous job's files, the root-owned ones from containers included. Tool downloads stay.
[ ! -d _work ] || find _work -mindepth 1 -maxdepth 1 ! -name _tool -exec rm -rf {} +

group=()
[ -z "$GROUP" ] || group=(--runnergroup "$GROUP")
ACTIONS_RUNNER_INPUT_TOKEN=$registration runuser -u "$owner" -- ./config.sh --unattended --ephemeral \
  --url "$URL" --name "$POOL-$owner-$slot-$(openssl rand -hex 3)" --labels "$LABELS" --work _work "${group[@]}"
