# Tests of staging before prod (MAIR-1492)

**In place**: the gate of the prod release. **Not in place**: everything that produces its results. The
gate therefore only warns until the Infra variable `STAGING_TESTS_REQUIRED` is `true`.

## The contract

`staging` runs the versions of one commit of App_versions, the last one that changed
`envs/staging/versions.yaml`. The tests write commit statuses **on that commit**:

| Context | Written by |
| --- | --- |
| `staging-tests/<image>`, one per service of the file except `database` and `liquibase-migrations` | the workflow of that service's repository |
| `staging-tests/e2e` | the user journeys, run from this repository |

The newest status of a context wins. `scripts/staging_results.py` reads them in *Release* to prod, and
refuses the release when one is missing, pending or failed. A new version on staging is a new commit, so
earlier results never vouch for it.

## What is left to build

1. **Access**: a WireGuard interface of its own on the staging machine (not the one of `phase1b`), a peer for
   the CI, a private Traefik entrypoint bound to that address, firewall rules limited to it, and the database
   route behind a variable that is off by default.
2. **"The image is applied"**: Argo CD notification setting `deployed/staging` on the commit of
   App_versions, plus an active check of the version served. No service exposes its version today.
3. **The suites**: a reusable workflow in `mairie360/CICD` called by each service (smoke, integration, active
   ZAP when the database is open, k6), the journeys here, a seed of staging and its reset.
4. **The CI of the services** with a mocked database (APIs) or a mocked API (BFF). Their docker-compose
   stacks with a real database stay until 1 to 3 run: removing them first would leave no integration test.

Set `STAGING_TESTS_REQUIRED` to `true` once every context above has been written by a real run.
