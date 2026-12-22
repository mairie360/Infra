#!/usr/bin/env python3
"""What a release writes for an environment, or why it is refused (MAIR-1371).

    scripts/release_plan.py promote --target staging|prod --versions-sha <sha> \
        --versions-repo <App_versions checkout> --out <dir>
    scripts/release_plan.py hotfix --service <image> --version <X.Y.Z> \
        --versions-repo <App_versions checkout> --out <dir>

promote reads envs/<source>/versions.yaml of App_versions at the given commit (dev for staging,
staging for prod) and prepares the target's:
  - `infra:` is the same infra-v* tag. It must be on main of this repository and never older than
    the target's (infrastructure is fixed forward, a rollback is refused);
  - each service keeps its image and takes the target's name of it: X.Y.Z-dev.N becomes X.Y.Z-rc.N
    on staging, X.Y.Z on prod. That tag must exist on GHCR with the SAME digest, which is what the
    service's own promotion publishes: a service not promoted yet stops the release.
For prod, the staging file of that commit must still be the one staging runs, since that is what
the staging checks vouch for.

    scripts/release_plan.py dev --infra <infra-vX.Y.Z> --versions-repo <App_versions checkout> --out <dir>

dev (release-dev.yml) only moves `infra:` of dev, to a version just applied there.

hotfix (MAIR-1371) starts from prod's current file and changes the version of one service, never
`infra:`.

Writes <out>/before.yaml, <out>/after.yaml (contents of envs/<target>/versions.yaml) and
<out>/plan.json, and prints the GitHub outputs. Needs PyYAML, git, skopeo.
Exit 0 (allowed) / 1 (refused) / 2 (usage).
"""

import argparse
import json
import os
import re
import subprocess
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = {"staging": "dev", "prod": "staging"}
REGISTRY = "ghcr.io/mairie360"
INFRA_TAG = re.compile(r"infra-v\d+\.\d+\.\d+")
SHA = re.compile(r"[0-9a-f]{40}")
IMAGE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
RELEASE = re.compile(r"\d+\.\d+\.\d+")
# Tags each environment may run: the prerelease family of mairie360/CICD (MAIR-1270), or the
# <env>-<sha> tags of its previous major.
FAMILIES = {
    "dev": re.compile(r"(?P<release>\d+\.\d+\.\d+)-dev\.(?P<n>\d+)|dev-(?P<sha>[0-9a-f]{7,40})"),
    "staging": re.compile(r"(?P<release>\d+\.\d+\.\d+)-rc\.(?P<n>\d+)|staging-(?P<sha>[0-9a-f]{7,40})"),
    "prod": RELEASE,
}
# Ansible phases (playbooks/site.yml): roles each one runs (MAIR-1407). Those of PER_ENV are run
# by the release on the promoted instance, those of GROUP by hand on the whole group.
PER_ENV = {"phase3": ("k8s_instance_link",)}
GROUP = {
    "phase1": ("k8s_node",), "phase1b": ("wireguard",), "phase2": ("k8s_argocd",),
    "phase5": ("github_runner",), "phase6": ("ops_runner",), "phase7": ("hub_probe",),
    "phase8": ("n8n_node",),
}
# Read by several roles: a change there may matter to any phase.
SHARED = ("ansible/inventory/", "ansible/playbooks/site.yml")


class Refused(Exception):
    pass


def git(repo, *args):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise Refused(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def is_ancestor(repo, old, new):
    return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", old, new], capture_output=True).returncode == 0


def parse(text, what):
    """The content of a versions.yaml, refused when it is not one."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise Refused(f"{what}: {exc}") from exc
    if not isinstance(data, dict) or set(data) != {"infra", "services"} or not isinstance(data["services"], dict):
        raise Refused(f"{what}: expected `infra:` and `services:`")
    for name, version in data["services"].items():
        if not isinstance(name, str) or not IMAGE.fullmatch(name) or not isinstance(version, str):
            raise Refused(f"{what}: services.{name} must be an image name with its version as a string")
    return data


def read_env(repo, rev, env):
    return parse(git(repo, "show", f"{rev}:envs/{env}/versions.yaml"), f"envs/{env}/versions.yaml at {rev}")


def dump(data):
    """versions.yaml as every writer produces it: `infra`, then the services in alphabetical order."""
    lines = [f"infra: {data['infra']}", "services:"]
    lines += [f'  {name}: "{version}"' for name, version in sorted(data["services"].items())]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ infra

def check_infra(tag, current, repo=ROOT, main="origin/main"):
    """The promoted tag exists on main, and is not older than the one the environment runs."""
    if not INFRA_TAG.fullmatch(str(tag)):
        raise Refused(f"infra {tag!r} is not an infra-vX.Y.Z tag")
    ref = f"refs/tags/{tag}"
    if subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}"], capture_output=True).returncode != 0:
        raise Refused(f"{tag} does not exist in mairie360/Infra")
    if not is_ancestor(repo, ref, main):
        raise Refused(f"{tag} is not on main")
    if current != tag:
        if not INFRA_TAG.fullmatch(str(current)):
            raise Refused(f"the environment runs infra {current!r}, which is not an infra-vX.Y.Z tag")
        if not is_ancestor(repo, f"refs/tags/{current}", ref):
            raise Refused(f"{tag} is older than {current}, which the environment runs: infrastructure is fixed "
                          "forward with a new version, never rolled back")


def changed_phases(old, new, repo=ROOT):
    """(phases to run on the instance, phases to run by hand on the group, terraform group root changed)."""
    if old == new:
        return [], [], False
    files = git(repo, "diff", "--name-only", f"refs/tags/{old}", f"refs/tags/{new}").splitlines()
    shared = any(f.startswith(SHARED) for f in files)

    def touched(roles):
        return any(f.startswith(f"ansible/roles/{role}/") for role in roles for f in files)

    per_env = [p for p, roles in PER_ENV.items() if shared or touched(roles)]
    group = [p for p, roles in GROUP.items() if shared or touched(roles)]
    group_root = any((f.startswith("terraform/orgs/mairie360/") and not f.startswith("terraform/orgs/mairie360/envs/"))
                     or f.startswith("terraform/modules/") for f in files)
    return per_env, group, group_root


# ------------------------------------------------------------------ images

def skopeo_digest(image, tag):
    result = subprocess.run(["skopeo", "inspect", "--no-tags", "--format", "{{.Digest}}", f"docker://{REGISTRY}/{image}:{tag}"],
                            capture_output=True, text=True)
    if result.returncode == 0:
        return result.stdout.strip()
    if re.search(r"manifest unknown|not found|name unknown", result.stderr, re.I):
        return None
    raise Refused(f"cannot read {REGISTRY}/{image}:{tag}: {result.stderr.strip()}")


def skopeo_tags(image):
    result = subprocess.run(["skopeo", "list-tags", f"docker://{REGISTRY}/{image}"], capture_output=True, text=True)
    if result.returncode != 0:
        raise Refused(f"cannot list the tags of {REGISTRY}/{image}: {result.stderr.strip()}")
    return json.loads(result.stdout)["Tags"]


def promoted_version(image, version, target, digest=skopeo_digest, tags=skopeo_tags):
    """The target's tag of the image `version` names, checked by digest."""
    source = SOURCES[target]
    match = FAMILIES[source].fullmatch(version)
    if not match:
        raise Refused(f"{image}: {version} is not a {source} version")
    wanted = digest(image, version)
    if wanted is None:
        raise Refused(f"{image}:{version} does not exist on {REGISTRY}")
    if target == "staging":
        candidates = [f"{match['release']}-rc.{match['n']}" if match["release"] else f"staging-{match['sha']}"]
    else:
        # The version prod publishes is computed at that time: X.Y.Z of the candidate, unless
        # another release came out meanwhile. The digest tells, newest version first.
        candidates = [match["release"]] if match["release"] else []
        candidates += sorted((t for t in tags(image) if RELEASE.fullmatch(t) and t not in candidates),
                             key=lambda t: [int(x) for x in t.split(".")], reverse=True)[:15]
    for candidate in candidates:
        if digest(image, candidate) == wanted:
            return candidate
    raise Refused(f"{image}: no {target} tag carries the image of {version}. Run promote-{target}.yml of its repository first")


# ------------------------------------------------------------------ commands

def plan_promote(args, digest=skopeo_digest, tags=skopeo_tags):
    repo, source = args.versions_repo, SOURCES[args.target]
    if not SHA.fullmatch(args.versions_sha):
        raise Refused("versions_sha must be a full 40-character commit of App_versions")
    if not is_ancestor(repo, args.versions_sha, "origin/main"):
        raise Refused(f"{args.versions_sha} is not on main of App_versions")
    head = git(repo, "rev-parse", "origin/main").strip()
    before = read_env(repo, head, args.target)
    wanted = read_env(repo, args.versions_sha, source)
    if args.target == "prod" and wanted != read_env(repo, head, "staging"):
        raise Refused(f"envs/staging/versions.yaml changed since {args.versions_sha[:7]}: only what staging runs now, "
                      "which its checks vouch for, can reach prod")
    check_infra(wanted["infra"], before["infra"])
    errors, services = [], dict(before["services"])
    for image, version in sorted(wanted["services"].items()):
        try:
            services[image] = promoted_version(image, version, args.target, digest, tags)
        except Refused as exc:
            if image in services:
                errors.append(str(exc))
            else:  # a service the source tries and the target does not run yet (compliance-api)
                print(f"::warning title={image} left out::{args.target} does not run it, and {exc}", file=sys.stderr)
    if errors:
        raise Refused("\n".join(errors))
    return args.target, head, before, {"infra": wanted["infra"], "services": services}


def plan_hotfix(args, digest=skopeo_digest):
    repo = args.versions_repo
    head = git(repo, "rev-parse", "origin/main").strip()
    before = read_env(repo, head, "prod")
    if args.service not in before["services"]:
        raise Refused(f"prod runs no image {args.service!r}: {', '.join(sorted(before['services']))}")
    if not RELEASE.fullmatch(args.version):
        raise Refused(f"{args.version!r} is not a released version (X.Y.Z)")
    if digest(args.service, args.version) is None:
        raise Refused(f"{REGISTRY}/{args.service}:{args.version} does not exist")
    return "prod", head, before, {"infra": before["infra"], "services": {**before["services"], args.service: args.version}}


def plan_dev(args):
    repo = args.versions_repo
    head = git(repo, "rev-parse", "origin/main").strip()
    before = read_env(repo, head, "dev")
    check_infra(args.infra, before["infra"])
    return "dev", head, before, {"infra": args.infra, "services": before["services"]}


def summary(target, before, after, plan):
    lines = [f"### Release to `{target}`", "", "| | Now | After |", "| --- | --- | --- |"]
    lines.append(f"| infra | `{before['infra']}` | {'unchanged' if not plan['infra_changed'] else '`' + after['infra'] + '`'} |")
    for name in sorted(after["services"]):
        old, new = before["services"].get(name), after["services"][name]
        lines.append(f"| {name} | `{old or '-'}` | {'unchanged' if old == new else '`' + new + '`'} |")
    if not plan["changed"]:
        lines += ["", "Nothing to do."]
    if plan["group_phases"]:
        lines += ["", f"**To run by hand on the group** (their roles changed, this release does not run them): {', '.join(plan['group_phases'])}. "
                      "Workflow *Operations*, action `site`."]
    if plan["group_root"]:
        lines += ["", "**To apply by hand**: the Terraform root of the group, `orgs/mairie360` (workflow *Terraform apply*)."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Plan a release (MAIR-1371)")
    commands = parser.add_subparsers(dest="command", required=True)
    promote = commands.add_parser("promote")
    promote.add_argument("--target", choices=sorted(SOURCES), required=True)
    promote.add_argument("--versions-sha", required=True)
    hotfix = commands.add_parser("hotfix")
    hotfix.add_argument("--service", required=True)
    hotfix.add_argument("--version", required=True)
    dev = commands.add_parser("dev")
    dev.add_argument("--infra", required=True)
    for command in (promote, hotfix, dev):
        command.add_argument("--versions-repo", required=True)
        command.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        target, head, before, after = {"promote": plan_promote, "hotfix": plan_hotfix, "dev": plan_dev}[args.command](args)
        per_env, group, group_root = changed_phases(before["infra"], after["infra"])
    except Refused as exc:
        for line in str(exc).splitlines():
            print(f"::error title=Release refused::{line}", file=sys.stderr)
        return 1
    plan = {
        "target": target, "versions_head": head, "infra": after["infra"], "infra_before": before["infra"],
        "infra_changed": before["infra"] != after["infra"], "services_changed": before["services"] != after["services"],
        "phases": per_env, "group_phases": group, "group_root": group_root,
    }
    plan["changed"] = plan["infra_changed"] or plan["services_changed"]
    os.makedirs(args.out, exist_ok=True)
    for name, content in (("before.yaml", dump(before)), ("after.yaml", dump(after)), ("plan.json", json.dumps(plan, indent=2) + "\n")):
        with open(os.path.join(args.out, name), "w", encoding="utf-8") as handle:
            handle.write(content)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(summary(target, before, after, plan))
    for key, value in plan.items():
        print(f"{key}={value if isinstance(value, str) else json.dumps(value)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
