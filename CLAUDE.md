# CLAUDE.md

Start with `README.md`, then the `CLAUDE.md` of the folder you work in (`terraform/`, `ansible/`,
`deploiment/`). Those were written when each was its own repository: where one says
`mairie360/ansible` or `mairie360/Deploiment`, `Promote`, or "the `staging` / `prod` branch", this
file wins.

## What the merge changed (epic MAIR-1367)

- **No environment branch.** `main` feeds dev. Staging and prod read this repository at the
  `infra-vX.Y.Z` tag named by `envs/<env>/versions.yaml` of `mairie360/App_versions`, which also
  holds the version of each service and the sealed `secrets.yaml`.
- **Releases** (`.github/workflows/release.yml`): `scripts/release_plan.py` decides and refuses,
  `scripts/release_tree.py` rebuilds the tree an environment runs so that the gates of
  `deploiment/scripts` (recette, RGAA, sealed secrets, image tags) run on it unmodified,
  `scripts/versions-commit.sh` writes. `hotfix.yml` changes one service of prod.
  Infrastructure is fixed forward: an older tag, or a plan that deletes, is refused.
- **Terraform**: `orgs/mairie360` (the group, applied by hand) and `orgs/mairie360/envs/<env>`
  (applied by releases). `terraform/docs/state-split.md`.
- **Operations** (`ops.yml` → `ansible/roles/ops_runner/files/mairie360-ops`): the wrapper is
  the security boundary, root on the Argo CD machine. It accepts closed lists of actions and phases,
  and `main` or an `infra-v*` tag of it. A new phase goes in the wrapper, `ops.yml` and
  `PER_ENV` / `GROUP` of `release_plan.py` (tests compare them).
- **Until the last environment is cut over** (`app_versions_envs` of
  `ansible/inventory/group_vars/all.yml`), the others still follow the former repository.

## Traps

- A called workflow gets its **environment secrets empty** unless its caller names them (never
  `inherit`, MAIR-681); a caller granting fewer permissions than the called workflow asks for is a
  startup failure without a message. `tests/test_changed_components.py` checks both.
- The concurrency group of a workflow must differ from those of the workflows it calls (deadlock).
- GitHub creates a missing environment without protection: create it, with its reviewers, first.
- `inventory/ci-<org>.yml` must keep `ansible_host` = `wg_ip` on the Argo CD machine: the roles open
  public SSH on any machine reached at another address.
- Public repository: `terraform` output goes through `terraform/scripts/mask-addresses.sh`.
- Never run `terraform apply` or a playbook against the real machines without being asked to.

## Conventions

English everywhere, conventional commits (they version `infra-v*`: `feat`, `fix`, `refactor`,
`chore(deps)` release), one ticket per commit subject. Tests of the repository in `tests/`, of each
component in its folder. Every pull request requests a review from the team (`.github/CODEOWNERS`).
