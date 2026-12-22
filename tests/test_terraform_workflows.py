"""Guards of the workflows that hold Scaleway keys (MAIR-803): python3 -m unittest discover -s tests

The apply key can change the infrastructure: it must only be reachable from the
approved `infra-apply` environment, on `main`, applying the plan a reviewer read.
Also tests terraform/scripts/plan-comment.sh and check-plan.py.
"""

import json
import pathlib
import subprocess
import tempfile
import unittest

import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github/workflows"


def load(name):
    data = yaml.safe_load((WORKFLOWS / name).read_text())
    # PyYAML reads the `on:` key as the boolean True.
    data["on"] = data.pop(True, data.get("on"))
    return data


def steps_text(job):
    return "\n".join(str(step.get("run", "")) + " " + str(step.get("uses", "")) for step in job.get("steps", []))


class Workflows(unittest.TestCase):
    def test_only_the_apply_job_uses_the_apply_environment(self):
        for path in WORKFLOWS.glob("*.yml"):
            for name, job in load(path.name).get("jobs", {}).items():
                env = job.get("environment")
                env = env.get("name") if isinstance(env, dict) else env
                if (path.name, name) != ("terraform-apply.yml", "apply"):
                    self.assertNotEqual(env, "infra-apply", f"{path.name}:{name}")

    def test_apply_is_manual_main_only_and_serialised(self):
        wf = load("terraform-apply.yml")
        self.assertEqual(list(wf["on"]), ["workflow_dispatch", "workflow_call"], "by hand or from a release, never on a push")
        self.assertEqual(wf["concurrency"], {"group": "terraform-apply-${{ inputs.root }}", "cancel-in-progress": False})
        for name in ("plan", "apply"):
            self.assertIn("github.ref == 'refs/heads/main'", wf["jobs"][name]["if"], name)

    def test_alert_rules_are_pushed_by_the_approved_apply_only(self):
        """MAIR-621: rules need the apply key (Cockpit full access), so the approved job."""
        wf = load("terraform-apply.yml")
        job = wf["jobs"]["apply"]
        self.assertIn("inputs.alert_rules", job["if"])
        self.assertIn("scripts/push-alert-rules.sh", steps_text(job))
        apply_step = next(s for s in job["steps"] if "apply -input=false" in str(s.get("run", "")))
        self.assertEqual(apply_step["if"], "needs.plan.outputs.changes == 'true'",
                         "without a Terraform change, only the rules are pushed")
        for name, other in wf["jobs"].items():
            if name != "apply":
                self.assertNotIn("push-alert-rules", steps_text(other), name)

    def test_apply_applies_the_plan_the_reviewer_saw(self):
        jobs = load("terraform-apply.yml")["jobs"]
        self.assertEqual(jobs["plan"]["environment"], "infra-plan")
        self.assertEqual(jobs["apply"]["environment"], "infra-apply")
        self.assertEqual(jobs["apply"]["needs"], "plan")
        plan, apply = steps_text(jobs["plan"]), steps_text(jobs["apply"])
        self.assertIn("-out=tfplan", plan)
        self.assertIn("GITHUB_STEP_SUMMARY", plan)
        self.assertIn("actions/download-artifact", apply)
        self.assertRegex(apply, r"apply [^\n]*tfplan")
        self.assertNotIn("-auto-approve", apply)
        self.assertNotRegex(apply, r"\bplan\b(?! file)")

    def test_pull_request_plans_never_get_the_apply_key_nor_forks(self):
        wf = load("terraform-plan.yml")
        self.assertEqual(list(wf["on"]), ["workflow_call"])
        caller = load("ci.yml")
        self.assertEqual(set(caller["on"]), {"push", "pull_request"}, "never pull_request_target")
        self.assertIn("head.repo.full_name == github.repository", caller["jobs"]["terraform-plan"]["if"])
        job = wf["jobs"]["plan"]
        self.assertEqual(job["environment"], "infra-plan")
        self.assertIn("head.repo.full_name == github.repository", job["if"])
        self.assertNotIn("apply", steps_text(job))

    def test_a_plan_that_deletes_is_refused_before_anyone_is_asked(self):
        """MAIR-1371: a promotion never destroys anything."""
        steps = load("terraform-apply.yml")["jobs"]["plan"]["steps"]
        names = [s.get("name", s.get("uses", "")) for s in steps]
        check = names.index("The plan deletes nothing")
        self.assertIn("show -json tfplan | scripts/check-plan.py", steps[check]["run"])
        self.assertLess(check, next(i for i, n in enumerate(names) if "upload-artifact" in n))

    def test_every_root_of_the_organisation_can_be_planned_and_applied(self):
        """MAIR-1410: one root per environment, next to the group's."""
        orgs = REPO / "terraform/orgs"
        roots = sorted(str(p.parent.relative_to(orgs.parent)) for p in orgs.rglob("backend.tf") if ".terraform" not in p.parts)
        self.assertEqual(sorted(load("terraform-plan.yml")["jobs"]["plan"]["strategy"]["matrix"]["root"]), roots)
        self.assertEqual(sorted(load("terraform-apply.yml")["on"]["workflow_dispatch"]["inputs"]["root"]["options"]), roots)
        checked = load("ci.yml")["jobs"]["terraform"]["with"]["roots"]
        for root in roots:
            self.assertIn(f'"terraform/{root}"', checked)

    def test_plan_errors_reach_the_comment_and_the_summary(self):
        # Infra#4: a plan that failed before terraform ran (no key) posted an empty comment.
        for name, job in (("terraform-plan.yml", "plan"), ("terraform-apply.yml", "plan")):
            self.assertRegex(steps_text(load(name)["jobs"][job]), r"2>&1 \| scripts/mask-addresses\.sh \| tee plan\.txt", name)

    def test_checkouts_do_not_keep_the_token(self):
        for path in WORKFLOWS.glob("*.yml"):
            for name, job in load(path.name).get("jobs", {}).items():
                for step in job.get("steps", []):
                    if str(step.get("uses", "")).startswith("actions/checkout"):
                        options = step.get("with", {})
                        # Only the checkouts of App_versions that the last step of the job pushes from,
                        # with the token of the versions app (never this repository's).
                        pushes = str(options.get("repository", "")).endswith("/App_versions") and "app_token" in str(options.get("token"))
                        self.assertIs(options.get("persist-credentials"), pushes, f"{path.name}:{name}")

    def test_third_party_actions_are_pinned_by_sha(self):
        for path in WORKFLOWS.glob("*.yml"):
            for name, job in load(path.name).get("jobs", {}).items():
                for step in job.get("steps", []):
                    uses = str(step.get("uses", ""))
                    if uses and not uses.startswith(("./", "mairie360/")):
                        self.assertRegex(uses, r"@[0-9a-f]{40}$", f"{path.name}:{name}")


class CheckPlan(unittest.TestCase):
    def run_check(self, *actions):
        plan = {"format_version": "1.2", "resource_changes": [
            {"address": f"r.{i}", "change": {"actions": a}} for i, a in enumerate(actions)]}
        return subprocess.run([str(REPO / "terraform/scripts/check-plan.py")], input=json.dumps(plan), capture_output=True, text=True)

    def test_creations_updates_imports_and_forgets_pass(self):
        self.assertEqual(self.run_check(["create"], ["update"], ["no-op"], ["read"], ["forget"]).returncode, 0)

    def test_deletions_and_replacements_fail_with_their_address(self):
        for actions, verb in ((["delete"], "deleted"), (["delete", "create"], "replaced"), (["create", "delete"], "replaced")):
            result = self.run_check(["update"], actions)
            self.assertEqual(result.returncode, 1, actions)
            self.assertIn(f"r.1 would be {verb}", result.stderr)

    def test_anything_but_a_plan_fails(self):
        result = subprocess.run([str(REPO / "terraform/scripts/check-plan.py")], input="{}", capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


class PlanComment(unittest.TestCase):
    def run_script(self, text, code):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(text)
        self.addCleanup(pathlib.Path(f.name).unlink)
        result = subprocess.run(
            ["bash", str(REPO / "terraform/scripts/plan-comment.sh"), "orgs/x", f.name, str(code)],
            capture_output=True, text=True, check=True,
        )
        return result.stdout

    def test_changes_show_the_plan_line(self):
        out = self.run_script("+ resource\nPlan: 2 to add, 0 to change, 0 to destroy.\n", 2)
        self.assertIn("terraform plan `orgs/x`: changes: Plan: 2 to add, 0 to change, 0 to destroy.", out)
        self.assertIn("+ resource", out)

    def test_no_change_and_error(self):
        self.assertIn(": no change", self.run_script("No changes.\n", 0))
        self.assertIn("**error** (exit code 1)", self.run_script("Error: boom\n", 1))

    def test_long_plans_are_cut_from_the_beginning(self):
        out = self.run_script("start\n" + "x" * 70000 + "\nPlan: 1 to add, 0 to change, 0 to destroy.\n", 2)
        self.assertLess(len(out), 65536)
        self.assertNotIn("start", out)
        self.assertIn("beginning cut", out)
        self.assertIn("Plan: 1 to add", out)


if __name__ == "__main__":
    unittest.main()
