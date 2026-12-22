#!/usr/bin/env python3
"""Did staging pass its tests on exactly the versions a prod release takes? (MAIR-1492)

    scripts/staging_results.py --versions-repo <App_versions checkout> --versions-sha <sha> --required true|false

The tests of staging (staging-tests.yml of each service, the user journeys e2e-staging.yml here)
write their result as commit statuses on the commit of App_versions that gave staging its
versions: `staging-tests/<image>` and `staging-tests/e2e`. This reads those of the last commit
that changed envs/staging/versions.yaml at <sha>. A missing, pending or failed one refuses the
release. With --required false (tests not in place yet) it only warns.
Needs git, gh, PyYAML.
"""

import argparse
import json
import os
import subprocess
import sys

import yaml

REPOSITORY = "mairie360/App_versions"
FILE = "envs/staging/versions.yaml"
# Images deployed together with another service and tested through it.
NOT_TESTED = {"database", "liquibase-migrations"}


def expected(versions):
    return sorted(f"staging-tests/{name}" for name in versions["services"] if name not in NOT_TESTED) + ["staging-tests/e2e"]


def problems(contexts, statuses):
    """{context: why} of the ones that do not vouch for the commit; the newest status wins."""
    latest = {}
    for status in statuses:  # newest first, as the API lists them
        latest.setdefault(status["context"], status)
    found = {}
    for context in contexts:
        status = latest.get(context)
        if status is None:
            found[context] = "no result"
        elif status["state"] != "success":
            found[context] = f"{status['state']}: {status.get('description') or ''} {status.get('target_url') or ''}".strip()
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description="Results of the staging tests (MAIR-1492)")
    parser.add_argument("--versions-repo", required=True)
    parser.add_argument("--versions-sha", required=True)
    parser.add_argument("--required", choices=["true", "false"], required=True)
    args = parser.parse_args(argv)
    git = ["git", "-C", args.versions_repo]
    commit = subprocess.run(git + ["log", "-1", "--format=%H", args.versions_sha, "--", FILE],
                            capture_output=True, text=True, check=True).stdout.strip()
    if not commit:
        print(f"::error::{FILE} does not exist at {args.versions_sha}", file=sys.stderr)
        return 1
    versions = yaml.safe_load(subprocess.run(git + ["show", f"{commit}:{FILE}"], capture_output=True, text=True, check=True).stdout)
    statuses, page = [], 1
    while True:
        result = subprocess.run(["gh", "api", f"repos/{REPOSITORY}/commits/{commit}/statuses?per_page=100&page={page}"],
                                capture_output=True, text=True)
        if result.returncode != 0:
            print(f"::error::cannot read the statuses of {commit}: {result.stderr.strip()}", file=sys.stderr)
            return 1
        batch = json.loads(result.stdout)
        statuses += batch
        if len(batch) < 100:
            break
        page += 1
    found = problems(expected(versions), statuses)
    level = "error" if args.required == "true" else "warning"
    for context, why in found.items():
        print(f"::{level} title={context}::{why} on App_versions {commit[:7]}", file=sys.stderr)
    text = f"Staging tests on App_versions `{commit}`: " + (f"{len(found)} missing or failed" if found else "all passed") + "\n"
    print(text, end="")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(text)
    return 1 if found and args.required == "true" else 0


if __name__ == "__main__":
    sys.exit(main())
