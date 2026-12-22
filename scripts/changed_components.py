#!/usr/bin/env python3
"""Components of the repository a push or a pull request touches (MAIR-1370).

    scripts/changed_components.py            # GitHub outputs: terraform, ansible, deploiment, e2e

A pull request only runs the checks of the folders it touches; the `gate` job of ci.yml always
runs and is the only required check, so a component left out never blocks a merge. Everything
runs when the base of the diff is unknown, or when what every component shares changes.
Environment: EVENT_NAME, BASE_SHA (base of the pull request or commit before the push), HEAD_SHA.
"""

import os
import re
import subprocess
import sys

COMPONENTS = {
    "terraform": r"^terraform/|^\.github/workflows/terraform-|^\.github/workflows/spoof-test\.yml$",
    # The followed images and the inventory are checked against deploiment/, and the ops wrapper
    # runs deploiment/scripts/seal-secrets.sh and verify.sh.
    "ansible": r"^ansible/|^\.github/workflows/(ansible-checks|ops)\.yml$"
               r"|^deploiment/(clusters/|charts/mairie360-stack/values\.yaml$|scripts/)",
    # recon and the alert endpoints compare values with terraform/ outputs.
    "deploiment": r"^deploiment/|^\.github/workflows/(deploiment-|external-|release|jira-|features-)",
    # bootstrap/: Traefik and cert-manager versions used by the ingress test. clusters/ (MAIR-541):
    # a values change must still show a key the chart stops reading.
    "e2e": r"^deploiment/(charts|tests/e2e|bootstrap|clusters)/|^\.github/workflows/deploiment-e2e\.yml$",
}
# The CI itself, and the tests and scripts of the whole repository.
SHARED = r"^\.github/workflows/ci\.yml$|^scripts/changed_components\.py$"


def components(files):
    """{component: touched} for the changed files; None (unknown) touches everything."""
    if files is None or any(re.search(SHARED, f) for f in files):
        return dict.fromkeys(COMPONENTS, True)
    return {name: any(re.search(pattern, f) for f in files) for name, pattern in COMPONENTS.items()}


def changed_files(base, head):
    if not re.fullmatch(r"[0-9a-f]{40}", base or "") or set(base) == {"0"}:
        return None
    # Merge base: what the pull request adds, not what main gained meanwhile.
    result = subprocess.run(["git", "diff", "--name-only", "-z", "--no-renames", f"{base}...{head}"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        print(f"::warning::cannot compare with {base}: every component is checked", file=sys.stderr)
        return None
    return [f for f in result.stdout.split("\0") if f]


def main():
    files = changed_files(os.environ.get("BASE_SHA"), os.environ.get("HEAD_SHA") or "HEAD")
    for name, touched in components(files).items():
        print(f"{name}={str(touched).lower()}")


if __name__ == "__main__":
    main()
