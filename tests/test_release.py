"""Releases (MAIR-1371): python3 -m unittest tests/test_release.py -v

Real git repositories, skopeo replaced by a dictionary: what is planned and refused, what the
rebuilt tree holds, what is written in App_versions, and how the workflows chain it.
"""

import contextlib
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import release_plan as plan  # noqa: E402
import release_tree as tree  # noqa: E402
import staging_results  # noqa: E402

IDENTITY = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, **IDENTITY}).stdout.strip()


def commit(repo, files, message="c"):
    for path, content in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(content)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


def versions(infra, **services):
    return plan.dump({"infra": infra, "services": {k.replace("_", "-"): v for k, v in services.items()}})


class Base(unittest.TestCase):
    """infra with v1.0.0 -> v1.1.0 -> v1.2.0 on main, and a tag off main; App_versions with its remote."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.infra = self.root / "infra"
        self.infra.mkdir()
        git(self.infra, "init", "-q", "-b", "main")
        values = "image: {repository: ghcr.io/mairie360/auth-api, tag: \"0.0.1\"}\ndatabase:\n  image:\n    tag: \"0.0.1\" # Postgres\n"
        commit(self.infra, {"deploiment/clusters/_base/prod.yaml": values,
                            "deploiment/clusters/mairie360/instances/prod/values.yaml": "domain: d\n",
                            "deploiment/clusters/mairie360/instances/prod/secrets.yaml": "stale\n",
                            "deploiment/clusters/other/instances/prod/values.yaml": "domain: o\n",
                            "deploiment/clusters/other/instances/prod/secrets.yaml": "theirs\n",
                            "ansible/roles/k8s_node/a": "1", "ansible/roles/k8s_instance_link/a": "1"})
        git(self.infra, "tag", "infra-v1.0.0")
        commit(self.infra, {"ansible/roles/k8s_instance_link/a": "2"})
        git(self.infra, "tag", "infra-v1.1.0")
        commit(self.infra, {"ansible/roles/k8s_node/a": "2", "terraform/orgs/mairie360/main.tf": "x"})
        git(self.infra, "tag", "infra-v1.2.0")
        git(self.infra, "checkout", "-qb", "side")
        commit(self.infra, {"x": "1"})
        git(self.infra, "tag", "infra-v9.0.0")
        git(self.infra, "checkout", "-q", "main")
        git(self.infra, "update-ref", "refs/remotes/origin/main", "main")
        for target in (mock.patch.object(plan, "ROOT", str(self.infra)),):
            target.start()
            self.addCleanup(target.stop)
        for function in (plan.check_infra, plan.changed_phases):
            defaults = function.__defaults__
            function.__defaults__ = tuple(str(self.infra) if d == str(REPO) else d for d in defaults)
            self.addCleanup(setattr, function, "__defaults__", defaults)

        src = self.root / "versions-src"
        src.mkdir()
        git(src, "init", "-q", "-b", "main")
        self.sha = commit(src, {
            "envs/dev/versions.yaml": versions("infra-v1.1.0", auth_api="1.3.0-dev.4", compliance_api="dev-1234567"),
            "envs/staging/versions.yaml": versions("infra-v1.0.0", auth_api="1.2.0-rc.9"),
            "envs/prod/versions.yaml": versions("infra-v1.0.0", auth_api="1.1.0"),
            "envs/prod/secrets.yaml": "sealed prod\n",
        })
        self.remote = self.root / "versions.git"
        git(self.root, "clone", "-q", "--bare", str(src), str(self.remote))
        self.versions = self.root / "app_versions"
        git(self.root, "clone", "-q", str(self.remote), str(self.versions))
        self.registry = {("auth-api", "1.3.0-dev.4"): "sha256:new", ("auth-api", "1.3.0-rc.4"): "sha256:new",
                         ("auth-api", "1.2.0-rc.9"): "sha256:old", ("auth-api", "1.2.0"): "sha256:old",
                         ("auth-api", "1.1.0"): "sha256:older", ("compliance-api", "dev-1234567"): "sha256:c"}

    def digest(self, image, tag):
        return self.registry.get((image, tag))

    def tags(self, image):
        return [t for i, t in self.registry if i == image]

    def push(self, files):
        work = self.root / "push"
        subprocess.run(["rm", "-rf", str(work)], check=True)
        git(self.root, "clone", "-q", str(self.remote), str(work))
        sha = commit(work, files)
        git(work, "push", "-q", "origin", "main")
        git(self.versions, "fetch", "-q", "origin")
        return sha

    def promote(self, target, sha=None):
        args = types.SimpleNamespace(target=target, versions_sha=sha or self.sha, versions_repo=str(self.versions))
        with contextlib.redirect_stderr(io.StringIO()):
            return plan.plan_promote(args, self.digest, self.tags)


class Promote(Base):
    def test_staging_takes_the_dev_versions_under_their_staging_names(self):
        target, head, before, after = self.promote("staging")
        self.assertEqual((target, head), ("staging", self.sha))
        self.assertEqual(before["services"], {"auth-api": "1.2.0-rc.9"})
        self.assertEqual(after, {"infra": "infra-v1.1.0", "services": {"auth-api": "1.3.0-rc.4"}},
                         "compliance-api, not promoted and not run by staging, is left out")

    def test_prod_takes_the_released_version_of_the_same_digest(self):
        self.assertEqual(self.promote("prod")[3]["services"], {"auth-api": "1.2.0"})
        # Another release took 1.2.0 meanwhile: the image came out as 1.2.1.
        self.registry[("auth-api", "1.2.0")] = "sha256:else"
        self.registry[("auth-api", "1.2.1")] = "sha256:old"
        self.assertEqual(self.promote("prod")[3]["services"], {"auth-api": "1.2.1"})

    def test_a_service_its_repository_did_not_promote_stops_the_release(self):
        del self.registry[("auth-api", "1.3.0-rc.4")]
        with self.assertRaisesRegex(plan.Refused, "Run promote-staging.yml"):
            self.promote("staging")
        self.registry[("auth-api", "1.3.0-rc.4")] = "sha256:rebuilt"
        with self.assertRaisesRegex(plan.Refused, "no staging tag carries the image"):
            self.promote("staging")

    def test_only_a_precise_commit_of_app_versions_main(self):
        for sha in ("main", self.sha[:12], ""):
            with self.subTest(sha), self.assertRaisesRegex(plan.Refused, "40-character"):
                self.promote("staging", sha or "x")
        git(self.versions, "checkout", "-qb", "other")
        with self.assertRaisesRegex(plan.Refused, "not on main"):
            self.promote("staging", commit(self.versions, {"envs/dev/versions.yaml": versions("infra-v1.2.0", auth_api="1.3.0-dev.4")}))

    def test_an_older_commit_gives_what_dev_ran_then(self):
        self.push({"envs/dev/versions.yaml": versions("infra-v1.2.0", auth_api="1.4.0-dev.1")})
        self.assertEqual(self.promote("staging")[3]["infra"], "infra-v1.1.0")

    def test_prod_only_takes_what_staging_runs_now(self):
        self.push({"envs/staging/versions.yaml": versions("infra-v1.1.0", auth_api="1.3.0-rc.4")})
        with self.assertRaisesRegex(plan.Refused, "only what staging runs now"):
            self.promote("prod")

    def test_the_infra_tag_is_on_main_and_never_goes_back(self):
        for infra, why in (("main", "not an infra"), ("v1.1.0", "not an infra"), ("infra-v1.5.0", "does not exist"),
                           ("infra-v9.0.0", "not on main")):
            sha = self.push({"envs/dev/versions.yaml": versions(infra, auth_api="1.3.0-dev.4")})
            with self.subTest(infra), self.assertRaisesRegex(plan.Refused, why):
                self.promote("staging", sha)
        sha = self.push({"envs/dev/versions.yaml": versions("infra-v1.0.0", auth_api="1.3.0-dev.4"),
                         "envs/staging/versions.yaml": versions("infra-v1.1.0", auth_api="1.2.0-rc.9")})
        with self.assertRaisesRegex(plan.Refused, "never rolled back"):
            self.promote("staging", sha)

    def test_phases_to_run_and_what_is_left_to_a_human(self):
        self.assertEqual(plan.changed_phases("infra-v1.0.0", "infra-v1.0.0"), ([], [], False))
        self.assertEqual(plan.changed_phases("infra-v1.0.0", "infra-v1.1.0"), (["phase3"], [], False))
        self.assertEqual(plan.changed_phases("infra-v1.1.0", "infra-v1.2.0"), ([], ["phase1"], True))

    def test_every_role_of_site_yml_belongs_to_a_phase(self):
        site = yaml.safe_load((REPO / "ansible/playbooks/site.yml").read_text())
        for play in site:
            if "roles" not in play:
                continue
            names = {r["role"] if isinstance(r, dict) else r for r in play["roles"]}
            known = {**plan.PER_ENV, **plan.GROUP}
            self.assertEqual(set(known[play["tags"][0]]), names, play["name"])

    def test_hotfix_changes_one_service_and_never_infra(self):
        def hotfix(service, version):
            args = types.SimpleNamespace(service=service, version=version, versions_repo=str(self.versions))
            return plan.plan_hotfix(args, self.digest)
        target, _, before, after = hotfix("auth-api", "1.2.0")
        self.assertEqual(target, "prod")
        self.assertEqual(after, {"infra": before["infra"], "services": {"auth-api": "1.2.0"}})
        for service, version, why in (("compliance-api", "1.0.0", "runs no image"), ("auth-api", "1.2.0-rc.9", "not a released"),
                                      ("auth-api", "7.0.0", "does not exist")):
            with self.subTest(version), self.assertRaisesRegex(plan.Refused, why):
                hotfix(service, version)

    def test_a_malformed_file_is_refused(self):
        for text in ("services: {}\n", "infra: a\nservices: []\n", "infra: a\nservices: {A: '1'}\n",
                     "infra: a\nservices: {a: 1.2}\n", "infra: a\nservices: {}\nextra: 1\n", "{"):
            with self.subTest(text), self.assertRaises(plan.Refused):
                plan.parse(text, "f")


class Tree(Base):
    def test_both_states_hold_the_manifests_of_their_tag_with_their_versions(self):
        before, after = self.root / "b.yaml", self.root / "a.yaml"
        before.write_text(versions("infra-v1.0.0", auth_api="1.1.0", database="4.1.1"))
        after.write_text(versions("infra-v1.1.0", auth_api="1.2.0", database="4.2.0"))
        out = self.root / "out"
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            tree.main(["--env", "prod", "--out", str(out), "--versions-repo", str(self.versions), "--before", str(before),
                       "--after", str(after), "--infra-repo", str(self.infra)])
        shas = dict(line.split("=") for line in printed.getvalue().split())
        for name, auth, database in (("current", "1.1.0", "4.1.1"), ("promoted", "1.2.0", "4.2.0")):
            text = git(out, "show", f"{shas[name]}:clusters/_base/prod.yaml")
            self.assertIn("# Postgres", text, "comments survive")
            data = yaml.safe_load(text)
            self.assertEqual((data["image"]["tag"], data["database"]["image"]["tag"]), (auth, database))
        self.assertEqual((out / "clusters/mairie360/instances/prod/secrets.yaml").read_text(), "sealed prod\n",
                         "the secrets of App_versions, not the copy of the tag")
        self.assertEqual((out / "clusters/other/instances/prod/secrets.yaml").read_text(), "theirs\n")

    def test_every_followed_image_of_the_repository_is_found(self):
        services = {n: "9.9.9" for n in ("auth-api", "mairie360-api", "bff-mairie360", "login-front", "mairie360-front",
                                         "database", "liquibase-migrations")}
        for path in ("clusters/_base/prod.yaml", "clusters/mairie360/instances/staging/values.yaml",
                     "clusters/mairie360/instances/dev/values.yaml"):
            text = (REPO / "deploiment" / path).read_text()
            self.assertGreaterEqual(tree.set_tags(text, services).count('"9.9.9"'), len(services), path)
            self.assertEqual(tree.set_tags(text, {}), text)


class Write(Base):
    SCRIPT = REPO / "scripts/versions-commit.sh"

    def write(self, before, after, env="staging"):
        (self.root / "b.yaml").write_text(before)
        (self.root / "a.yaml").write_text(after)
        return subprocess.run(["bash", str(self.SCRIPT), str(self.versions), env, str(self.root / "b.yaml"), str(self.root / "a.yaml"), "why"],
                              capture_output=True, text=True, env={**os.environ, "ACTOR": "someone"})

    def log(self):
        return git(self.remote, "log", "--reverse", "--format=%s", f"{self.sha}..main").splitlines()

    def test_infra_first_then_the_services_and_only_that_environment(self):
        result = self.write(versions("infra-v1.0.0", auth_api="1.2.0-rc.9"), versions("infra-v1.1.0", auth_api="1.3.0-rc.4"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log(), ["chore(staging): infra infra-v1.1.0", "chore(staging): service versions"])
        self.assertEqual(git(self.remote, "diff", "--name-only", self.sha, "main"), "envs/staging/versions.yaml")
        first = plan.parse(git(self.remote, "show", "main~1:envs/staging/versions.yaml"), "f")
        self.assertEqual(first, {"infra": "infra-v1.1.0", "services": {"auth-api": "1.2.0-rc.9"}})
        self.assertEqual(result.stdout.strip(), "commit=" + git(self.remote, "rev-parse", "main"))

    def test_an_unchanged_infra_gives_one_commit(self):
        self.assertEqual(self.write(versions("infra-v1.0.0", auth_api="1.2.0-rc.9"), versions("infra-v1.0.0", auth_api="1.3.0-rc.4")).returncode, 0)
        self.assertEqual(self.log(), ["chore(staging): service versions"])

    def test_refused_when_the_environment_moved_since_the_plan(self):
        self.push({"envs/staging/versions.yaml": versions("infra-v1.0.0", auth_api="1.2.5-rc.1")})
        result = self.write(versions("infra-v1.0.0", auth_api="1.2.0-rc.9"), versions("infra-v1.1.0", auth_api="1.3.0-rc.4"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("start it again", result.stderr)

    def test_another_environment_moving_is_not_a_conflict(self):
        self.push({"envs/dev/versions.yaml": versions("infra-v1.2.0", auth_api="1.3.0-dev.5")})
        self.assertEqual(self.write(versions("infra-v1.0.0", auth_api="1.2.0-rc.9"), versions("infra-v1.1.0", auth_api="1.3.0-rc.4")).returncode, 0)
        self.assertIn("1.3.0-dev.5", git(self.remote, "show", "main:envs/dev/versions.yaml"))


class StagingResults(unittest.TestCase):
    def test_the_newest_status_of_each_context_counts(self):
        contexts = staging_results.expected({"services": {"auth-api": "1", "database": "1", "liquibase-migrations": "1"}})
        self.assertEqual(contexts, ["staging-tests/auth-api", "staging-tests/e2e"])
        ok = [{"context": c, "state": "success"} for c in contexts]
        self.assertEqual(staging_results.problems(contexts, ok), {})
        self.assertEqual(list(staging_results.problems(contexts, ok[:1])), ["staging-tests/e2e"])
        for state in ("failure", "pending", "error"):
            self.assertIn("staging-tests/e2e", staging_results.problems(contexts, [{"context": "staging-tests/e2e", "state": state}] + ok))


def workflow(name):
    data = yaml.safe_load((REPO / ".github/workflows" / name).read_text())
    data["on"] = data.pop(True)
    return data


def needs(job):
    value = job.get("needs") or []
    return [value] if isinstance(value, str) else value


class Workflows(unittest.TestCase):
    def setUp(self):
        self.release = workflow("release.yml")
        self.jobs = self.release["jobs"]

    def after(self, name, ancestor, jobs=None):
        jobs = jobs or self.jobs
        return any(n == ancestor or self.after(n, ancestor, jobs) for n in needs(jobs[name]))

    def test_order_approval_then_terraform_secrets_verify_then_the_versions(self):
        chain = ["plan", "approve", "terraform", "secrets", "verify", "write", "jira"]
        for earlier, later in zip(chain, chain[1:]):
            self.assertTrue(self.after(later, earlier), f"{later} runs after {earlier}")
        self.assertTrue(self.after("verify", "site"))
        for name in ("terraform", "secrets", "site", "verify", "write"):
            self.assertTrue(self.after(name, "approve"), f"nothing changes before the approval: {name}")

    def test_the_approval_is_the_environment_of_the_target(self):
        self.assertEqual(self.jobs["approve"]["environment"], "promote-${{ inputs.target }}")
        self.assertEqual(workflow("hotfix.yml")["jobs"]["approve"]["environment"], "promote-prod")
        # What comes before must not ask for one: it would be approved without its checks.
        for name in ("plan", "tree", "verify-staging", "staging-tests", "rgaa-global", "recette"):
            self.assertNotIn("environment", self.jobs[name], name)

    def test_one_release_per_environment_and_no_shared_group_with_what_it_calls(self):
        self.assertEqual(self.release["concurrency"], {"group": "release-${{ inputs.target }}", "cancel-in-progress": False})
        self.assertEqual(workflow("hotfix.yml")["concurrency"], {"group": "release-prod", "cancel-in-progress": False})
        called = {j["uses"].rsplit("/", 1)[1] for w in ("release.yml", "release-dev.yml") for j in workflow(w)["jobs"].values()
                  if str(j.get("uses", "")).startswith("./.github/workflows/")}
        self.assertEqual(called, {"deploiment-checks.yml", "terraform-apply.yml", "ops.yml"})
        for name in called:
            group = str((workflow(name).get("concurrency") or {}).get("group", ""))
            self.assertFalse(group.startswith("release-"), f"{name}: {group} would deadlock with its caller")
            self.assertIn("workflow_call", workflow(name)["on"])

    def test_an_unchanged_infra_skips_terraform_and_ansible(self):
        self.assertIn("needs.plan.outputs.infra_changed == 'true'", self.jobs["terraform"]["if"])
        for name, previous in (("secrets", "terraform"), ("site", "secrets"), ("verify", "secrets")):
            self.assertIn(f"needs.{previous}.result == 'success'", self.jobs[name]["if"], name)
        condition = " ".join(self.jobs["write"]["if"].split())
        self.assertIn("(needs.verify.result == 'success' || needs.plan.outputs.infra_changed == 'false')", condition)

    def test_infrastructure_runs_at_the_released_tag_on_the_root_of_the_environment(self):
        self.assertEqual(self.jobs["terraform"]["with"], {"root": "orgs/mairie360/envs/${{ inputs.target }}", "ref": "${{ needs.plan.outputs.infra }}"})
        for name in ("secrets", "site", "verify"):
            self.assertEqual(self.jobs[name]["with"]["ref"], "${{ needs.plan.outputs.infra }}")
            self.assertEqual(self.jobs[name]["with"]["env"], "${{ inputs.target }}")
        self.assertIn("refs/tags/", self.jobs["validate"]["with"]["ref"])

    def test_a_failed_gate_of_prod_stops_the_release(self):
        condition = " ".join(self.jobs["approve"]["if"].split())
        for gate in ("verify-staging", "staging-tests", "rgaa-global", "recette"):
            self.assertIn(gate, needs(self.jobs["approve"]))
            self.assertIn(f"needs.{gate}.result == 'success'", condition)
        self.assertIn("inputs.target == 'staging' ||", condition)

    def test_releases_only_start_by_hand_from_main(self):
        for name in ("release.yml", "hotfix.yml"):
            data = workflow(name)
            self.assertEqual(list(data["on"]), ["workflow_dispatch"], name)
            self.assertEqual(data["jobs"]["plan"]["if"], "github.ref == 'refs/heads/main'")
            for job in data["jobs"].values():
                self.assertNotIn("write", json.dumps(job.get("permissions", {})), "the run's token writes nothing")
        self.assertIn("versions_sha", self.release["on"]["workflow_dispatch"]["inputs"])
        self.assertTrue(self.release["on"]["workflow_dispatch"]["inputs"]["versions_sha"]["required"])

    def test_the_versions_app_key_only_reaches_the_jobs_that_write(self):
        holders = set()
        for path in sorted((REPO / ".github/workflows").glob("*.yml")):
            for name, job in workflow(path.name)["jobs"].items():
                # A caller only names the secret: its own value there is empty (environment secret).
                if "VERSIONS_APP" in json.dumps(job) and "uses" not in job:
                    holders.add((path.name, name))
                    self.assertEqual(job["environment"], "app-versions", f"{path.name}:{name}")
                    self.assertEqual(job["runs-on"], "ubuntu-latest", "never on the Argo CD machine")
        self.assertEqual(holders, {("ops.yml", "commit-secrets"), ("release.yml", "write"), ("hotfix.yml", "write"), ("release-dev.yml", "write")})

    def test_dev_is_written_last_and_only_when_enabled(self):
        jobs = workflow("release-dev.yml")["jobs"]
        self.assertIn("vars.INFRA_RELEASES == 'true'", jobs["version"]["if"])
        for name in ("terraform", "secrets", "verify"):
            self.assertTrue(self.after("write", name, jobs))
        self.assertIn("needs.verify.result == 'success'", jobs["write"]["if"])

    def test_no_environment_branch_left(self):
        for path in (REPO / ".github/workflows").glob("*.yml"):
            self.assertIsNone(re.search(r"origin/(staging|prod)\b|refs/heads/(staging|prod)\b", path.read_text()), path.name)


if __name__ == "__main__":
    unittest.main()
