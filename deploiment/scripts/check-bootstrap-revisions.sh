#!/usr/bin/env bash
# =============================================================================
# The bootstrap add-ons follow each machine's revision (MAIR-346).
#
#   ./scripts/check-bootstrap-revisions.sh [bootstrap-dir]   (default: bootstrap)
#
# The root `platform` Application applies bootstrap/appsets/ from `main` to
# every machine at once. A version or values written in an AppSet manifest
# would therefore reach prod on merge, skipping staging. So every
# ApplicationSet that targets instance machines (clusters generator selecting
# mairie360.fr/role=instance) must:
#
#   - use goTemplate and pair the cluster (matrix) with envs/<env>/versions.yaml of
#     mairie360/App_versions, <env> being its mairie360.fr/env label (MAIR-1372);
#   - read every source from this repository, under deploiment/bootstrap/, at the `infra:`
#     tag of that file (main for dev): no Helm repository (`chart:`), no fixed
#     revision, no `$values` ref to another revision.
#
# Also refuses a domain or an IP in cert-manager's AppSet and values (MAIR-157:
# shared by every group). Fails, naming the file, on the first broken rule of
# each AppSet. Needs python3 with PyYAML.
# Tests: tests/scripts/mair_346_bootstrap_revisions_test.sh
# =============================================================================
set -euo pipefail

DIR="${1:-bootstrap}"

python3 - "$DIR" <<'PY'
import glob, os, re, sys, yaml

root = sys.argv[1]
REPO = "https://github.com/mairie360/Infra.git"
VERSIONS_REPO = "https://github.com/mairie360/App_versions.git"
VERSIONS_FILE = 'envs/{{ index .metadata.labels "mairie360.fr/env" }}/versions.yaml'
REVISION = '{{ if eq (index .metadata.labels "mairie360.fr/env") "dev" }}main{{ else }}{{ .infra }}{{ end }}'
failed = False


def err(path, msg):
    global failed
    print(f"::error file={path}::{msg}")
    failed = True


def selects_instances(sel):
    """matchLabels role=instance, or a matchExpressions `In` listing instance."""
    if (sel.get("matchLabels") or {}).get("mairie360.fr/role") == "instance":
        return True
    for expr in sel.get("matchExpressions") or []:
        if (expr.get("key") == "mairie360.fr/role" and expr.get("operator") == "In"
                and "instance" in (expr.get("values") or [])):
            return True
    return False


def targets_instances(spec):
    """Top-level generators that select instance clusters, alone or in a matrix."""
    for gen in spec.get("generators") or []:
        for g in [gen] + list((gen.get("matrix") or {}).get("generators") or []):
            if g.get("clusters") is not None and selects_instances(g["clusters"].get("selector") or {}):
                return gen
    return None


def reads_versions(gen):
    """The cluster is paired with the versions.yaml of its environment."""
    for g in (gen.get("matrix") or {}).get("generators") or []:
        git = g.get("git") or {}
        if (git.get("repoURL") == VERSIONS_REPO and git.get("revision") == "main"
                and [f.get("path") for f in git.get("files") or []] == [VERSIONS_FILE]):
            return True
    return False


seen = 0
appsets = glob.glob(os.path.join(root, "appsets", "*.yaml")) + glob.glob(os.path.join(root, "appsets", "*.yml"))
for path in sorted(appsets):
    for doc in yaml.safe_load_all(open(path)):
        if not doc or doc.get("kind") != "ApplicationSet":
            continue
        spec = doc.get("spec") or {}
        generator = targets_instances(spec)
        if generator is None:
            continue
        seen += 1
        name = doc["metadata"]["name"]
        if spec.get("goTemplate") is not True:
            err(path, f"{name}: goTemplate must be true (the revision expression is a Go template)")
        if not reads_versions(generator):
            err(path, f"{name}: the clusters generator must be paired (matrix) with {VERSIONS_FILE} of App_versions")
        tspec = (doc.get("spec") or {}).get("template", {}).get("spec", {})
        sources = list(tspec.get("sources") or [])
        if tspec.get("source"):
            sources.append(tspec["source"])
        if not sources:
            err(path, f"{name}: no source")
        for src in sources:
            if "chart" in src:
                err(path, f"{name}: source `chart: {src['chart']}` reads a Helm repository; "
                          "pin the version in bootstrap/addons/<addon>/Chart.yaml instead")
            if src.get("repoURL") != REPO:
                err(path, f"{name}: source {src.get('repoURL')} is not this repository")
            if str(src.get("targetRevision")) != REVISION:
                err(path, f"{name}: targetRevision {src.get('targetRevision')!r} "
                          f"must be '{REVISION}' (the machine's revision)")
            if not str(src.get("path", "")).startswith("deploiment/bootstrap/"):
                err(path, f"{name}: path {src.get('path')!r} is outside deploiment/bootstrap/")

if seen == 0:
    err(os.path.join(root, "appsets"), "no ApplicationSet targets the instance machines")

# MAIR-157: cert-manager's configuration is shared by every group, so it
# names no host and no address at all. A hostname is any dotted name ending
# in a 2-6 letter label, except label/annotation key prefixes
# (`mairie360.fr/role`), Go template paths (`.metadata.annotations`), file
# names and this repository's URL, which the AppSet must carry.
hostname = re.compile(r"(?<![\w.$/-])[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,6}(?![\w./-])")
FILE_EXT = re.compile(r"\.(?:md|ya?ml|json|tpl|txt|sh|git)$", re.I)
ipv4 = re.compile(r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b")
ipv6 = re.compile(r"(?<![\w:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])")
for path in (os.path.join(root, "appsets", "cert-manager-appset.yaml"),
             os.path.join(root, "addons", "cert-manager", "values.yaml")):
    if os.path.exists(path):
        for n, line in enumerate(open(path), 1):
            text = line.split("#", 1)[0] if not line.lstrip().startswith("#") else line
            text = text.replace(REPO, "").replace(VERSIONS_REPO, "")
            hosts = [h for h in hostname.findall(text) if not FILE_EXT.search(h)]
            if hosts or ipv4.search(text) or ipv6.search(text):
                err(path, f"line {n}: cert-manager's AppSet and values must name no host and no IP "
                          f"(MAIR-157): {line.strip()}")

if not failed:
    print(f"OK: {seen} instance ApplicationSet(s) read bootstrap/ at the machine's revision")
sys.exit(1 if failed else 0)
PY
