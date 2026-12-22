#!/usr/bin/env bash
# MAIR-1473 / MAIR-1372: what the instances ApplicationSet gives Argo CD for each environment.
# The templatePatch is a Go template: it is evaluated here with Helm's engine (same functions as
# Argo CD's goTemplate) on the parameters each generator produces.
#   - cut over (app_versions_envs): two sources, Infra (main for dev, the `infra:` tag for the
#     others) and App_versions as `versions`; the tags come as global.versions;
#   - not cut over: no source in the patch, so the single source of the former Deploiment
#     repository stays; its folder is only excluded from that generator once cut over.
# Needs ansible-core, helm, python3 with PyYAML.
set -euo pipefail
cd "$(dirname "$0")/.."
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT

render() { ansible-playbook tests/render/mair_1473_instances_appset.yml -e "{\"envs\": $1}" -e "out=$2" >"$TMP/log" 2>&1 || { cat "$TMP/log"; exit 1; }; }
render '[]' "$TMP/none.yaml"
render '["dev","staging"]' "$TMP/two.yaml"

mkdir -p "$TMP/chart/templates"
printf 'apiVersion: v2\nname: t\nversion: 0.1.0\n' >"$TMP/chart/Chart.yaml"
patch() { # <appset> <params yaml> <out>
  python3 - "$1" "$TMP/chart/templates/p.yaml" <<'PY'
import sys, yaml
patch = yaml.safe_load(open(sys.argv[1]))["spec"]["templatePatch"]
open(sys.argv[2], "w").write("{{- with .Values.params }}\n" + patch + "\n{{- end }}\n")
PY
  printf '%s\n' "$2" >"$TMP/values.yaml"
  helm template t "$TMP/chart" -f "$TMP/values.yaml" >"$3"
}
FILE='params: {path: {basename: %s, path: envs/%s}, infra: infra-v2.3.0, services: {auth-api: 1.4.2, database: 4.2.0}}'
patch "$TMP/two.yaml" "$(printf "$FILE" dev dev)" "$TMP/dev.yaml"
patch "$TMP/two.yaml" "$(printf "$FILE" staging staging)" "$TMP/staging.yaml"
patch "$TMP/two.yaml" 'params: {path: {basename: prod, path: clusters/mairie360/instances/prod}}' "$TMP/prod.yaml"

python3 - "$TMP" <<'PY'
import json, sys, yaml
tmp = sys.argv[1]
load = lambda n: yaml.safe_load(open(f"{tmp}/{n}.yaml"))
INFRA, VERSIONS = "https://github.com/mairie360/Infra.git", "https://github.com/mairie360/App_versions.git"
OLD = "https://github.com/mairie360/Deploiment.git"
failed = False
def check(label, ok):
    global failed
    print(f"  {'OK  ' if ok else 'FAIL'}  {label}")
    failed |= not ok

none, two = load("none"), load("two")
gens = none["spec"]["generators"]
check("nothing cut over: only the former repository is scanned",
      [g["git"]["repoURL"] for g in gens] == [OLD] and len(gens[0]["git"]["directories"]) == 1)
gens = two["spec"]["generators"]
check("cut over: one versions.yaml per environment, never a glob",
      gens[0]["git"]["repoURL"] == VERSIONS
      and [f["path"] for f in gens[0]["git"]["files"]] == ["envs/dev/versions.yaml", "envs/staging/versions.yaml"])
check("cut over: the former folders are excluded, or the Application would be generated twice",
      [d["path"].rsplit("/")[-1] for d in gens[1]["git"]["directories"] if d.get("exclude")] == ["dev", "staging"])
check("the default source is the former repository", two["spec"]["template"]["spec"]["source"]["repoURL"] == OLD)

for env, revision in (("dev", "main"), ("staging", "infra-v2.3.0")):
    p = load(env)
    chart, versions = p["spec"]["sources"]
    check(f"{env}: the single source is removed", "source" in p["spec"] and p["spec"]["source"] is None)
    check(f"{env}: manifests of Infra at {revision}",
          chart["repoURL"] == INFRA and chart["targetRevision"] == revision
          and chart["path"] == "deploiment/charts/mairie360-stack")
    check(f"{env}: release named after the environment", chart["helm"]["releaseName"] == env)
    check(f"{env}: values of Infra, then the sealed secrets of App_versions",
          chart["helm"]["valueFiles"] == [f"../../clusters/_base/{env}.yaml",
                                          f"../../clusters/mairie360/instances/{env}/values.yaml",
                                          f"$versions/envs/{env}/secrets.yaml"]
          and chart["helm"]["ignoreMissingValueFiles"] is True)
    check(f"{env}: tags passed as global.versions",
          json.loads(chart["helm"]["values"]) == {"global": {"versions": {"auth-api": "1.4.2", "database": "4.2.0"}}})
    check(f"{env}: versions of App_versions main",
          versions == {"repoURL": VERSIONS, "targetRevision": "main", "ref": "versions"})
    paths = p["metadata"]["annotations"]["argocd.argoproj.io/manifest-generate-paths"].split(";")
    check(f"{env}: rendered again only for its own paths",
          f"/envs/{env}" in paths and "/deploiment/charts/mairie360-stack" in paths
          and not any(x in ("/", ".") for x in paths))
check("dev syncs by itself", load("dev")["spec"]["syncPolicy"].get("automated") == {"prune": True, "selfHeal": True})
check("staging is synced by hand", "automated" not in load("staging")["spec"]["syncPolicy"])
prod = load("prod")
check("prod, not cut over, keeps its source", "source" not in prod["spec"] and "sources" not in prod["spec"] and "metadata" not in prod)
sys.exit(failed)
PY
