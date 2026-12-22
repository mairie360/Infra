#!/usr/bin/env bash
# Write a release into envs/<env>/versions.yaml of App_versions (MAIR-1371).
#
#   scripts/versions-commit.sh <App_versions checkout> <env> <before.yaml> <after.yaml> <reason>
#
# <before.yaml> and <after.yaml> come from scripts/release_plan.py. One commit per part, in this
# order: `infra:` (the manifests), then the services. Refused when the environment no longer runs
# <before.yaml>: what was approved is the difference between the two. Another environment moving
# meanwhile is fine, the push is tried again on top of it. Prints `commit=<sha>` (the last one).
# Optional: RUN_URL and ACTOR, shown in the commits. The checkout must be able to push.
set -euo pipefail
[ $# -eq 5 ] || { echo "usage: $0 <App_versions checkout> <env> <before.yaml> <after.yaml> <reason>" >&2; exit 2; }
checkout=$1 env=$2 before=$(realpath "$3") after=$(realpath "$4") reason=$5
case "$env" in dev | staging | prod) ;; *) echo "unknown environment '$env'" >&2; exit 2 ;; esac
file="envs/$env/versions.yaml"
infra=$(sed -n 's/^infra: *//p' "$after")
trailer="Written by mairie360/Infra, started by ${ACTOR:-unknown}. ${RUN_URL:-}"

cd "$checkout"
git config user.name "mairie360-release"
git config user.email "mairie360-release@users.noreply.github.com"
for attempt in 1 2 3 4 5; do
  git fetch --quiet origin main
  git checkout --quiet --force -B main FETCH_HEAD
  if ! diff <(python3 -c 'import sys, yaml; print(yaml.safe_load(open(sys.argv[1])))' "$file") \
            <(python3 -c 'import sys, yaml; print(yaml.safe_load(open(sys.argv[1])))' "$before") >/dev/null; then
    echo "::error title=Release::$file changed since the release was planned: start it again" >&2
    exit 1
  fi
  # The infra line alone, then the whole file.
  sed "s|^infra: .*|infra: $infra|" "$before" >"$file"
  if ! git diff --quiet HEAD -- "$file" && ! cmp -s "$before" "$file"; then
    git commit --quiet -m "chore($env): infra $infra" -m "$reason" -m "$trailer" -- "$file"
  fi
  cp "$after" "$file"
  if ! git diff --quiet HEAD -- "$file"; then
    git commit --quiet -m "chore($env): service versions" -m "$reason" -m "$trailer" -- "$file"
  fi
  if git push --quiet origin HEAD:refs/heads/main; then
    echo "commit=$(git rev-parse HEAD)"
    exit 0
  fi
  echo "main moved meanwhile, trying again ($attempt/5)" >&2
done
echo "could not push $file" >&2
exit 1
