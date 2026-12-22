# Releases

`envs/<env>/versions.yaml` of [App_versions](https://github.com/mairie360/App_versions) says what an
environment runs: `infra:`, a tag `infra-vX.Y.Z` of this repository, and one version per service.

| | How it moves |
| --- | --- |
| dev, services | by itself, when a service publishes its dev image |
| dev, `infra:` | by itself after a merge here: tag, Terraform, ansible, then the file (`release-dev.yml`) |
| staging, prod | workflow *Release*, by hand, after approval |
| one service of prod, urgently | workflow *Hotfix*, by hand, after approval |

## Releasing

1. Promote each service first: its own `promote-staging.yml` / `promote-prod.yml` runs its gates and
   gives the image its `X.Y.Z-rc.N` / `X.Y.Z` tag. A service not promoted stops the release.
2. Take the commit of App_versions you tested, 40 characters. For prod it must be what staging runs now.
3. *Release* → environment, commit. Read the summary of the first job: what moves, and what is left
   to a human (the Terraform root of the group, phases of the whole group).
4. Approve `promote-<env>`, and, when `infra:` moves, the Terraform plan and the ansible runs.
5. Sync the Application in Argo CD (staging and prod are synced by hand).

A release whose `infra:` does not move skips Terraform and ansible altogether.

## Going back

- **Services**: `git revert` the commit `chore(<env>): service versions` in App_versions, then sync.
  The database schema does not go back: releases only expand it, so the previous services run on it.
- **`infra:`**: never. Fix it in a new version; an older tag and a plan that deletes are both refused.

## Hotfix

It changes one service of prod and nothing else, from what prod runs now, to a version its
repository already released. Then bring the fix to dev and staging: the next release to prod takes
staging's versions, and would bring the bug back.

## When it stops

| Message | What to do |
| --- | --- |
| `no staging tag carries the image` | run `promote-staging.yml` of that service |
| `only what staging runs now … can reach prod` | staging moved since that commit: take the new one, once tested |
| `changed since the release was planned` | someone wrote that environment meanwhile: start again |
| `is older than …, which the environment runs` | see *Going back* |
| Stopped after Terraform or ansible | nothing was written in App_versions: fix, then start the same release again; both are idempotent |
