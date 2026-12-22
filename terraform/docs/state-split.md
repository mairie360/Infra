# Splitting the state per environment (MAIR-1410)

Before: `orgs/mairie360` held the group and the three instances in one state. After:

| Root | State | Holds |
| --- | --- | --- |
| `orgs/mairie360` | `orgs/mairie360.tfstate` (unchanged key) | Argo CD machine, n8n, alerting, probes, records shared by the group |
| `orgs/mairie360/envs/<env>` | `orgs/mairie360/<env>.tfstate` | one instance: machine, buckets, vault secrets, Cockpit sources, its records |

Nothing is destroyed or recreated: the group **forgets** the instances (`removed` blocks with
`destroy = false`, `moved.tf`), each environment **imports** its own (`imports.tf`). A release then
applies one environment without reading the others.

## Before

1. **Code that was never applied.** When the state was split, 71 resources were merged on `main` and
   not applied: every DNS record, the templates bucket and its two keys, the logs source, plus six
   updates (security groups, CORS). They are not part of the split: the first apply of each root
   creates them. Decide whether you want them; the DNS zone in particular must exist at Scaleway
   (`domain not found` on 2026-12-22), or its records fail. If somebody applied them in the former
   root meanwhile, set `adopt_pending = true` in the three environments to import them instead.
2. The *Terraform plan* comments of the pull request: `0 to destroy` for the four roots, `N to import`
   for the environments, and nothing to add or change beyond point 1, except what an import cannot read
   back: `acl` / `force_destroy` on the buckets and `private@<project>` -> `private` on their ACL (the same
   ACL is written again). Any `destroy` or `replace`: stop. Checked on Infra#62: 71 resources to add before the
   split, 71 after it over the four roots.
3. Nobody else applies: the state is locked during each step, not between them.
4. Keep a copy of the state on the workstation (it holds no secret value):
   `scripts/tf.sh orgs/mairie360 state pull > ~/mairie360-before-split.tfstate`

## Split

From `main`, once merged, with the workflow *Terraform apply* or from a workstation (`scripts/tf.sh`),
**in this order**:

1. `orgs/mairie360/envs/dev`, then `staging`, then `prod`: each imports its resources. Until step 2
   both states know them, which is harmless as long as nothing else is applied.
2. `orgs/mairie360`: forgets them.
3. Plan the four roots again: `No changes` everywhere.
4. In a pull request, set `adopt_existing = false` in the `terraform.tfvars` of the three
   environments: the lookups by name that found the resources to import are no longer needed.

The environments go first on purpose: were step 1 to fail half way, the group still holds everything.

## Going back

- Before step 2: `scripts/tf.sh <env root> state rm` on what was imported, or delete the new state.
  The group's state never changed.
- After step 2: restore the copy, `scripts/tf.sh orgs/mairie360 state push ~/mairie360-before-split.tfstate`
  (raise its `serial` first), and check `main` out **before** the split to plan with it.

**Never apply an older version of the code after the split**: it would plan the instances in the
group's state again. CI applies refuse any plan that deletes or replaces something
(`scripts/check-plan.py`), and a release refuses an `infra-v*` tag older than the running one.

## Afterwards

- `ansible/scripts/inventory-from-terraform.py` takes the outputs of the four roots (see its header).
- `scripts/push-alert-rules.sh` and `scripts/issue-cockpit-tokens.sh` take the root as argument.
