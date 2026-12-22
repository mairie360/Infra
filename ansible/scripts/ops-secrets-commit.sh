#!/usr/bin/env bash
# Commit on App_versions of a secrets.yaml sealed by the Operations workflow (MAIR-803, MAIR-1371).
#
#   ORG=<org> ENV_NAME=<env> scripts/ops-secrets-commit.sh <App_versions checkout> <secrets.yaml>
#
# Copies the file to envs/<env>/secrets.yaml and pushes ONE commit touching nothing else onto
# main. No pull request: the run was approved in its environment, and the file only holds
# ciphertext a reviewer cannot read. Never copied from one environment to another: each file is
# encrypted with the key of its own instance. Nothing to do when the file is unchanged.
# Optional: ACTOR and RUN_URL (shown in the commit). The checkout must be able to push.
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: $0 <App_versions checkout> <secrets.yaml>" >&2
  exit 2
fi
checkout=$1
sealed=$(realpath "$2")
: "${ORG:?}" "${ENV_NAME:?}"

for value in "$ORG" "$ENV_NAME"; do
  [[ "$value" =~ ^[a-z0-9][a-z0-9-]*$ ]] || { echo "invalid name '$value'" >&2; exit 2; }
done
grep -Eq '^[[:space:]]*kind: SealedSecret[[:space:]]*$' "$sealed" || { echo "$sealed holds no SealedSecret" >&2; exit 1; }
# A plain Secret in the bundle would be published in clear: SealedSecrets only.
if grep -Eq '^[[:space:]]*(-[[:space:]]+)?kind: Secret[[:space:]]*$' "$sealed"; then
  echo "$sealed holds a plain Secret: refused" >&2
  exit 1
fi

cd "$checkout"
[ -f "envs/$ENV_NAME/versions.yaml" ] || { echo "envs/$ENV_NAME: no such environment in App_versions" >&2; exit 1; }
target="envs/$ENV_NAME/secrets.yaml"
git config user.name "mairie360-ops"
git config user.email "mairie360-ops@users.noreply.github.com"
for attempt in 1 2 3 4 5; do
  git fetch --quiet origin main
  git checkout --quiet --force -B main FETCH_HEAD
  cp "$sealed" "$target"
  git add -- "$target"
  if git diff --cached --quiet; then
    echo "$target is unchanged: no commit."
    exit 0
  fi
  git commit --quiet -m "chore($ENV_NAME): seal secrets" \
    -m "Sealed for $ORG-$ENV_NAME by the Operations workflow of mairie360/Infra, started by ${ACTOR:-unknown}. ${RUN_URL:-}"
  if git push --quiet origin HEAD:refs/heads/main; then
    echo "$target committed: $(git rev-parse HEAD)"
    exit 0
  fi
  echo "main moved meanwhile, trying again ($attempt/5)" >&2
done
echo "could not push $target" >&2
exit 1
