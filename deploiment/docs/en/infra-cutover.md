# Moving the platform to Infra + App_versions

Runbook of epic MAIR-1367. `ansible` and `Deploiment` are folders of `mairie360/Infra`; what an
environment runs is `envs/<env>/versions.yaml` of `mairie360/App_versions`. Merging the pull
requests changes nothing on the machines: every step below is run by an operator, dev first, and
each one can be checked and undone before the next.

## 1. Repositories and settings

1. **Merge Infra with a merge commit** (allow it in Settings → General, then disallow it again): a
   squash would flatten the imported history of both repositories.
2. Ruleset of `main` on Infra: required check `CI gate`, and only that one.
3. Settings → Actions of Infra: "Require approval for all external contributors". Self-hosted runners
   will serve this public repository.
4. Create `mairie360/App_versions`, **public** like the others: Argo CD reads it without credentials,
   and it only holds versions and ciphertext. Ruleset of `main`: no deletion, no force push, pull
   request with code owner review, bypass for the versions app and `github-actions`.
5. **Versions app**: a GitHub App with *Contents: read and write* and *Commit statuses: read and
   write*, installed on `App_versions` only. `VERSIONS_APP_ID` / `VERSIONS_APP_PK` go to the Infra
   environment `app-versions` and to the organization secrets of the service repositories.
6. GitHub environments of Infra. GitHub creates a missing environment **without any protection** at
   the first run: create them before. All of them: deployment branch `main` only.

   | Environment | Reviewers | Secrets |
   | --- | --- | --- |
   | `infra-plan` (exists; no branch limit, it plans pull requests) | no | read-only Scaleway key |
   | `infra-apply` (exists) | yes | apply Scaleway key |
   | `ops-mairie360-dev`, `-staging`, `-prod` | yes | key of the `ci-ansible` application |
   | `promote-staging`, `promote-prod` | yes | none |
   | `app-versions` | no (the approval came before) | versions app |

   `N8N_WEBHOOK_SECRET` stays an organization secret.

## 2. Terraform

Split the states: [state-split.md](../../../terraform/docs/state-split.md).

## 3. First version

Tag the merged commit `infra-v1.0.0` by hand and push the tag. The three `versions.yaml` start with it.

Check that `App_versions` says what runs **now**: compare it with the `prod` and `staging` branches
and the `main` of the former repository, and copy again whatever moved since it was written.

## 4. The Argo CD machine

From a workstation, once, with the `ansible/` folder of Infra and your `inventory/hosts.yml`:

1. Install the runner's GitHub App on Infra.
2. Tell the promotions of the former repositories to stop: from here their runners move to Infra.
3. `ansible-playbook playbooks/site.yml --limit 'mairie360_argocd:mairie360_instances' --tags phase5,phase6 --diff`
4. On GitHub, Infra lists the runners `mairie360-argocd-mairie360` and `mairie360-ops-mairie360`.
   Run *Operations* → `verify` on dev.
5. `--tags phase2`: the root Application, the projects and the bootstrap ApplicationSets now come
   from Infra. The add-ons are the same charts at the same versions; Argo CD shows them `Synced`.
   `envs/<env>/versions.yaml` must exist for the three environments before this step.

Undo: the same phases from the former `ansible` checkout.

## 5. One environment at a time

For `dev`, then `staging`, then `prod`:

1. Add it to `app_versions_envs` (`ansible/inventory/group_vars/all.yml`), in a pull request.
2. *Operations* → `site`, `group`, `phase2` (or from a workstation).
3. In Argo CD the Application keeps its name and gets two sources. **Before syncing, read its diff**:
   it must be empty, or only hold what you know moved. dev syncs by itself; it is the rehearsal.
4. `scripts/verify.sh`, through *Operations* → `verify`.

Undo: take it out of the list and run `phase2` again; the former repository is still there.

After dev: in each service repository, once `mairie360/CICD` has released the job (v6.9.0) and the versions
app exists, bump its CICD pins and add to `cicd.yml`:

```yaml
    with:
      versions_repository: mairie360/App_versions
    secrets:
      VERSIONS_APP_ID: ${{ secrets.VERSIONS_APP_ID }}
      VERSIONS_APP_PK: ${{ secrets.VERSIONS_APP_PK }}
```

Not before: the input is unknown to the releases pinned today, and without the secrets the pipeline of `main`
fails. Until a service has it, move its version with a pull request on `envs/dev/versions.yaml`.

## 6. Releases

1. Infra variable `INFRA_RELEASES` = `true`: from now on each merge that calls for a version is
   tagged and applied to dev.
2. First release to staging, then to prod: [releases.md](releases.md).

## 7. Closing

1. Variable `DEPLOIMENT_RETIRED` = `true` on Infra: its monthly attack scenarios start, those of the
   former repository stop with its archiving.
2. Pull request removing what only served the move: `legacy_deploiment_repo_url`,
   `deploiment_env_revisions`, the image updater (role `k8s_argocd`, `image-updater-app.yaml`), the
   former repository in `projects.yaml`, the `secrets.yaml` of `clusters/mairie360/instances/*`.
3. `mairie360/CICD`: `promote-all.yml` opened pull requests on the former repository; releases replace it.
4. Archive `ansible` and `Deploiment` with a last commit pointing here. Look at their unmerged
   branches first (`gh api repos/mairie360/Deploiment/branches`): nothing imported them.
5. Remove the runner App from the two archived repositories and revoke `DEPLOIMENT_GIT_TOKEN`.
