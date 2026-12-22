#!/usr/bin/env python3
"""Refuse a saved Terraform plan that deletes or replaces a resource (MAIR-1371).

    terraform -chdir=<root> show -json tfplan | scripts/check-plan.py

prevent_destroy only protects what is still in the code: a resource an older version of the code
does not know would be planned as a deletion. A resource that leaves the state without being
destroyed (`removed` block, action "forget") is accepted.
"""

import json
import sys


def deletions(plan):
    """[(address, actions)] of the resources the plan would delete, replacements included."""
    return [(change["address"], change["change"]["actions"]) for change in plan.get("resource_changes") or []
            if "delete" in change["change"]["actions"]]


def main():
    plan = json.load(sys.stdin)
    if "format_version" not in plan:
        print("::error::not a terraform plan (terraform show -json)", file=sys.stderr)
        return 2
    found = deletions(plan)
    for address, actions in found:
        print(f"::error title=Terraform plan::{address} would be {'replaced' if len(actions) > 1 else 'deleted'}", file=sys.stderr)
    if found:
        print("A CI apply never deletes: fix forward with a new version, or apply from a workstation.", file=sys.stderr)
        return 1
    print("No resource deleted or replaced.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
