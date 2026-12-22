#!/usr/bin/env bash
# Push the alert rules of alerts/ to the Cockpit ruler of a root (MAIR-621).
#
#   scripts/push-alert-rules.sh orgs/<org>              # alerts/group/, the group's probes source
#   scripts/push-alert-rules.sh orgs/<org>/envs/<env>   # alerts/instance/, that instance's metrics source
#
# Each file is a namespace of its own (one rule group per file); __ENV__ is
# replaced by the env. A namespace is replaced as a whole: re-running is
# idempotent. The URL comes from the Terraform outputs of the root (MAIR-1410:
# one state per environment); the ruler takes the IAM secret key
# (SCW_SECRET_KEY, ObservabilityFullAccess: the Apply workflow's key) as
# X-Auth-Token.
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "usage: $0 orgs/<org>[/envs/<env>]" >&2
  exit 2
fi
root=${1%/}
repo=$(cd "$(dirname "$0")/.." && pwd)
if [[ "$root" =~ ^orgs/([a-z0-9-]+)(/envs/([a-z0-9-]+))?$ ]] && [ -d "$repo/$root" ]; then
  org=${BASH_REMATCH[1]}
  env=${BASH_REMATCH[3]:-}
else
  echo "no such root: $root" >&2
  exit 2
fi
: "${SCW_SECRET_KEY:?SCW_SECRET_KEY (key with ObservabilityFullAccess) is required}"

push() { # <ruler base url> <namespace> <file> <label>
  local url="${1%/}/prometheus/config/v1/rules/$2"
  local code
  code=$(curl -sS -o /dev/stderr -w '%{http_code}' -X POST "$url" \
    -H "X-Auth-Token: $SCW_SECRET_KEY" -H 'Content-Type: application/yaml' \
    --data-binary @"$3")
  if [ "${code:0:1}" != 2 ]; then
    echo "$4: ruler answered $code for namespace $2" >&2
    exit 1
  fi
  echo "$4: namespace $2 pushed"
}

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
if [ -z "$env" ]; then
  dir=group label="group $org"
  url=$("$repo/scripts/tf.sh" "$root" output -json probes | jq -r .metrics_url)
else
  dir=instance label="$org/$env"
  url=$("$repo/scripts/tf.sh" "$root" output -json instance | jq -r .cockpit_metrics_url)
fi
for f in "$repo/alerts/$dir"/*.yml; do
  [ -e "$f" ] || continue
  sed "s/__ENV__/$env/g" "$f" > "$tmp"
  push "$url" "$(basename "$f" .yml)" "$tmp" "$label"
done
