#!/usr/bin/env python3
"""The deploiment/ tree an environment runs, as a git repository of its own (MAIR-1371).

    scripts/release_tree.py --env prod --out <dir> --versions-repo <App_versions checkout> \
        --before <versions.yaml> --after <versions.yaml> [--secrets-rev <rev>]

An environment is made of two repositories: the manifests of mairie360/Infra at the `infra:` tag
of its versions.yaml, and the image tags and sealed secrets of App_versions. The gates of
deploiment/scripts (recette.py, rgaa-global.py, jira-recette-sync.py, check-instance-secrets.sh,
check-image-tags.sh) read ONE tree and compare two commits of it. This script rebuilds both
states in a new repository <dir>: the deploiment/ folder at the tag, the tags of versions.yaml
written in the values files of the environment, its secrets.yaml from App_versions. Prints the
GitHub outputs `current` and `promoted`, the two commits.
Needs PyYAML and git.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys

import yaml

ORG = "mairie360"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXED = {"GIT_AUTHOR_NAME": "release", "GIT_AUTHOR_EMAIL": "release@invalid", "GIT_COMMITTER_NAME": "release",
         "GIT_COMMITTER_EMAIL": "release@invalid", "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
         "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z"}
REPOSITORY = re.compile(r"""repository:\s*["']?ghcr\.io/mairie360/([a-z0-9-]+)["']?""")
TAG = re.compile(r"""(\btag:\s*)("[^"]*"|'[^']*'|[^\s,}#]+)""")


# Subcharts whose values leave the repository to the chart (jira-recette-sync.py, DEFAULT_IMAGES).
DEFAULT_IMAGES = {"database": "database", "liquibase": "liquibase-migrations"}


def indent_of(line):
    return len(line) - len(line.lstrip())


def block_of(lines, number):
    """Lines of the YAML block (same or deeper indentation) holding line <number>."""
    depth, first, last = indent_of(lines[number]), number, number
    outside = lambda line: line.strip() and not line.lstrip().startswith("#") and indent_of(line) < depth
    while first > 0 and not outside(lines[first - 1]):
        first -= 1
    while last + 1 < len(lines) and not outside(lines[last + 1]):
        last += 1
    return first, lines[first:last + 1]


def image_of(lines, number):
    """Name of the mairie360 image the `tag:` of line <number> belongs to, None for another image."""
    if match := REPOSITORY.search(lines[number]):
        return match[1]
    first, block = block_of(lines, number)
    depth = indent_of(lines[number])
    for line in block:
        if indent_of(line) == depth and line.lstrip().startswith("repository:"):
            match = REPOSITORY.search(line)
            return match[1] if match else None
    # `database:` / `  image:` / `    tag:`: the chart's own repository.
    if first >= 1 and lines[first - 1].strip() == "image:":
        for line in reversed(lines[:first - 1]):
            if line.strip() and not line.lstrip().startswith("#") and indent_of(line) < indent_of(lines[first - 1]):
                return DEFAULT_IMAGES.get(line.strip().rstrip(":")) if indent_of(line) == 0 else None
    return None


def set_tags(text, services):
    """The values file with the tag of every listed image replaced, comments and layout kept."""
    lines = text.split("\n")
    for number, line in enumerate(lines):
        if line.lstrip().startswith("#") or not TAG.search(line):
            continue
        image = image_of(lines, number)
        if image in services:
            lines[number] = TAG.sub(lambda m: f'{m[1]}"{services[image]}"', line, count=1)
    return "\n".join(lines)


def run(*args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, **kwargs).stdout


def write_state(out, env, versions, secrets, infra_repo):
    """Replace the working tree of <out> by one state and commit it. Returns the commit."""
    for name in os.listdir(out):
        if name != ".git":
            path = os.path.join(out, name)
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
    archive = run("git", "-C", infra_repo, "archive", f"refs/tags/{versions['infra']}:deploiment")
    subprocess.run(["tar", "-x", "-C", out], input=archive, check=True)
    base = os.path.join(out, "clusters", "_base", f"{env}.yaml")
    clusters = os.path.join(out, "clusters")
    files = [base] if os.path.exists(base) else []
    for org in sorted(os.listdir(clusters)):
        folder = os.path.join(clusters, org, "instances", env)
        if os.path.isdir(folder):
            files.append(os.path.join(folder, "values.yaml"))
            # App_versions holds the environments of ORG; another group's instance keeps its own.
            if org != ORG:
                continue
            for stale in ("images.yaml", "secrets.yaml"):
                if os.path.exists(os.path.join(folder, stale)):
                    os.remove(os.path.join(folder, stale))
            if secrets is not None:
                with open(os.path.join(folder, "secrets.yaml"), "wb") as handle:
                    handle.write(secrets)
    for path in files:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(set_tags(text, versions["services"]))
    environment = {**os.environ, **FIXED}
    run("git", "-C", out, "add", "-A", "-f")
    run("git", "-C", out, "commit", "-q", "--allow-empty", "-m", f"{env} at {versions['infra']}", env=environment)
    return run("git", "-C", out, "rev-parse", "HEAD").decode().strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rebuild the tree an environment runs (MAIR-1371)")
    parser.add_argument("--env", choices=["staging", "prod"], required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--versions-repo", required=True)
    parser.add_argument("--before", required=True)
    parser.add_argument("--after", required=True)
    parser.add_argument("--secrets-rev", default="origin/main")
    parser.add_argument("--infra-repo", default=ROOT)
    args = parser.parse_args(argv)
    shown = subprocess.run(["git", "-C", args.versions_repo, "show", f"{args.secrets_rev}:envs/{args.env}/secrets.yaml"], capture_output=True)
    secrets = shown.stdout if shown.returncode == 0 else None
    os.makedirs(args.out)
    run("git", "init", "-q", "-b", "main", args.out)
    commits = {}
    for name, path in (("current", args.before), ("promoted", args.after)):
        with open(path, encoding="utf-8") as handle:
            commits[name] = write_state(args.out, args.env, yaml.safe_load(handle), secrets, args.infra_repo)
    # recette.py reads origin/<env> in one of its commands: never a remote here.
    for name, commit in commits.items():
        print(f"{name}={commit}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
