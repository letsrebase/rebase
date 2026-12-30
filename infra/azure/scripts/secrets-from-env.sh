#!/usr/bin/env bash
# Copy secrets from an .env on standard input into a vault, printing names and no value.
# REBASE_GITHUB_TOKEN becomes the secret rebase-github-token, which is what the Terraform
# of the app reads.
#
# usage: ssh <host> cat /opt/hub/.env | secrets-from-env.sh <vault> <VARIABLE[=SETTING]>...
#   VARIABLE=SETTING when the app reads the value under another name.
set -euo pipefail

vault=${1:?usage: secrets-from-env.sh <vault> <VARIABLE[=SETTING]>...}
shift
[ $# -gt 0 ] || { echo "secrets-from-env.sh: name at least one variable" >&2; exit 2; }

declare -A values
while IFS= read -r line || [ -n "$line" ]; do
  [[ $line =~ ^[A-Z_][A-Z0-9_]*= ]] || continue
  value=${line#*=}
  # As Compose reads it: one pair of quotes is dropped, and outside quotes ` #` starts a comment.
  if [[ $value =~ ^\"([^\"]*)\"([[:space:]]+#.*)?$ || $value =~ ^\'([^\']*)\'([[:space:]]+#.*)?$ ]]; then value=${BASH_REMATCH[1]}; else value=${value%% #*}; value=${value%"${value##*[![:space:]]}"}; fi
  values[${line%%=*}]=$value
done

missing=()
for pair in "$@"; do [ -n "${values[${pair%%=*}]:-}" ] || missing+=("${pair%%=*}"); done
if [ ${#missing[@]} -gt 0 ]; then
  echo "secrets-from-env.sh: missing or empty, nothing written: ${missing[*]}" >&2
  exit 1
fi

for pair in "$@"; do
  setting=${pair#*=}
  secret=$(tr 'A-Z_' 'a-z-' <<<"$setting")
  printf '%s' "${values[${pair%%=*}]}" | az keyvault secret set --vault-name "$vault" --name "$secret" --file /dev/stdin --encoding utf-8 --output none
  echo "$vault/$secret"
done
