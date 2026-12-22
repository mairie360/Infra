#!/usr/bin/env python3
"""What a phase of site.yml would change, for the reviewer of its approval (MAIR-1407).

    scripts/phase_diff.py --phase phase3 --from infra-v1.0.0 --to infra-v1.1.0|main

Prints, as Markdown, the commits and the diff of the roles the phase runs (and of the inventory
and site.yml, which every phase reads) between the version the environment runs and the one the
phase would apply. Never fails on an empty diff: a phase can be run again on purpose.
"""

import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from release_plan import GROUP, PER_ENV, ROOT, SHARED  # noqa: E402

LIMIT = 60_000  # a job summary holds 1 MiB; beyond this nobody reads it in a run page
REVISION = re.compile(r"infra-v\d+\.\d+\.\d+|main")


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, check=True).stdout


def main(argv=None):
    parser = argparse.ArgumentParser(description="Diff of a phase's roles (MAIR-1407)")
    parser.add_argument("--phase", choices=sorted({**PER_ENV, **GROUP}), required=True)
    parser.add_argument("--from", dest="before", required=True)
    parser.add_argument("--to", dest="after", required=True)
    args = parser.parse_args(argv)
    for revision in (args.before, args.after):
        if not REVISION.fullmatch(revision):
            print(f"not an infra-vX.Y.Z tag nor main: {revision!r}", file=sys.stderr)
            return 2
    refs = ["origin/main" if r == "main" else f"refs/tags/{r}" for r in (args.before, args.after)]
    paths = [f"ansible/roles/{role}" for role in {**PER_ENV, **GROUP}[args.phase]] + list(SHARED)
    span = f"{refs[0]}..{refs[1]}"
    log = git("log", "--oneline", "--no-decorate", span, "--", *paths)
    diff = git("diff", span, "--", *paths)
    print(f"### `{args.phase}`: `{args.before}` → `{args.after}`\n")
    if not diff:
        print("No change in the roles of this phase, the inventory or `site.yml`: running it only corrects drift.")
        return 0
    print(f"```\n{log or '(no commit)'}```\n")
    cut = diff if len(diff) <= LIMIT else diff[:LIMIT] + f"\n[... {len(diff) - LIMIT} more characters]\n"
    # A fence longer than any in the diff, which can hold Markdown.
    fence = "`" * (max((len(m) for m in re.findall(r"`{3,}", cut)), default=2) + 1)
    print(f"{fence}diff\n{cut}{fence}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
