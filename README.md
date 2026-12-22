# Infra

Everything the Mairie 360 platform runs on: machines, clusters and Kubernetes manifests.

| Folder | Holds | Read first |
| --- | --- | --- |
| [`terraform/`](terraform/README.md) | Scaleway machines, buckets, vault, DNS, IAM, alerting | one state for the group, one per environment |
| [`ansible/`](ansible/README.md) | system base, k3s, WireGuard, Argo CD, runners, sealing of the secrets | phases of `playbooks/site.yml` |
| [`deploiment/`](deploiment/README.md) | Helm chart, values, Argo CD bootstrap, compliance, external attack scenarios | what Argo CD deploys |

**Which version runs where** is not here: it is `envs/<env>/versions.yaml` of
[mairie360/App_versions](https://github.com/mairie360/App_versions), i.e. a tag `infra-vX.Y.Z` of this
repository and one version per service.

- `main` deploys to **dev** only. `release-dev.yml` tags it and applies Terraform and ansible there.
- **staging** and **prod** move with the workflow *Release*, after approval, at a tag:
  [releases](deploiment/docs/en/releases.md).
- Operations on the machines (sealing, checks, phases): workflow *Operations*,
  [ansible/README.md](ansible/README.md#running-from-the-ci-mair-803).
- Moving from the former `ansible` and `Deploiment` repositories:
  [infra-cutover](deploiment/docs/en/infra-cutover.md).

## Checks

A pull request runs the checks of the folders it touches, behind one required check, `CI gate`.
This repository is public: no address, key or token in a tracked file, a log or a comment.

```bash
python3 -m unittest discover -s tests            # workflows, releases, layout (PyYAML)
python3 -m unittest discover -s terraform/tests
helm unittest deploiment/charts/mairie360-stack
```
