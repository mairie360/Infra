"""CI per component (MAIR-1370) and layout of the repository (MAIR-1369): python3 -m unittest tests/test_changed_components.py"""

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import changed_components as cc  # noqa: E402

CI = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text())


def touched(*files):
    return {name for name, yes in cc.components(files).items() if yes}


class Components(unittest.TestCase):
    def test_each_folder_triggers_its_own_checks(self):
        for path, expected in (
            ("terraform/iam/main.tf", {"terraform"}),
            ("ansible/roles/wireguard/tasks/main.yml", {"ansible"}),
            ("deploiment/docs/en/releases.md", {"deploiment"}),
            ("deploiment/charts/mairie360-stack/templates/ingress.yaml", {"deploiment", "e2e"}),
            # Read by the ansible tests (followed images) and by the operations wrapper.
            ("deploiment/clusters/mairie360/instances/dev/values.yaml", {"deploiment", "e2e", "ansible"}),
            ("deploiment/scripts/seal-secrets.sh", {"deploiment", "ansible"}),
            (".github/workflows/ops.yml", {"ansible"}),
            (".github/workflows/release.yml", {"deploiment"}),
            ("README.md", set()),
        ):
            with self.subTest(path):
                self.assertEqual(touched(path), expected)
        self.assertEqual(touched("terraform/a", "ansible/b"), {"terraform", "ansible"})

    def test_a_change_of_the_ci_or_an_unknown_base_checks_everything(self):
        self.assertEqual(touched(".github/workflows/ci.yml"), set(cc.COMPONENTS))
        self.assertEqual(set(k for k, v in cc.components(None).items() if v), set(cc.COMPONENTS))
        self.assertIsNone(cc.changed_files("0" * 40, "HEAD"))
        self.assertIsNone(cc.changed_files("", "HEAD"))

    def test_every_component_output_is_used_by_a_job(self):
        self.assertEqual(set(CI["jobs"]["changes"]["outputs"]), set(cc.COMPONENTS))
        text = (REPO / ".github/workflows/ci.yml").read_text()
        for name in cc.COMPONENTS:
            self.assertIn(f"needs.changes.outputs.{name} == 'true'", text)


class Gate(unittest.TestCase):
    """The step of the `gate` job, run on the results GitHub would give it."""

    def run_gate(self, **results):
        jobs = {name: {"result": "success"} for name in CI["jobs"]["gate"]["needs"]}
        jobs.update({k.replace("_", "-"): {"result": v} for k, v in results.items()})
        with tempfile.NamedTemporaryFile() as summary:
            return subprocess.run(["bash", "-e", "-c", CI["jobs"]["gate"]["steps"][0]["run"]], capture_output=True,
                                  env={**os.environ, "RESULTS": json.dumps(jobs), "GITHUB_STEP_SUMMARY": summary.name}).returncode

    def test_needs_every_other_job_and_always_runs(self):
        gate = CI["jobs"]["gate"]
        self.assertEqual(set(gate["needs"]), set(CI["jobs"]) - {"gate"})
        self.assertEqual(gate["if"], "always()")

    def test_passes_when_components_are_left_out(self):
        self.assertEqual(self.run_gate(), 0)
        self.assertEqual(self.run_gate(terraform="skipped", ansible="skipped", deploiment_e2e="skipped"), 0)

    def test_fails_when_any_job_failed_or_was_cancelled(self):
        for name in CI["jobs"]["gate"]["needs"]:
            for result in ("failure", "cancelled"):
                with self.subTest(job=name, result=result):
                    self.assertNotEqual(self.run_gate(**{name: result}), 0)

    def test_what_always_runs_may_not_be_skipped(self):
        for name in ("changes", "secret-scan", "repository"):
            self.assertNotEqual(self.run_gate(**{name: "skipped"}), 0, name)


class CalledWorkflows(unittest.TestCase):
    """A called workflow asking for more than its caller job grants is a startup failure of the run."""

    def test_callers_grant_what_the_local_workflows_ask_for(self):
        rank = {"none": 0, "read": 1, "write": 2}
        for path in sorted((REPO / ".github/workflows").glob("*.yml")):
            caller = yaml.safe_load(path.read_text())
            for name, job in caller["jobs"].items():
                uses = str(job.get("uses", ""))
                if not uses.startswith("./"):
                    continue
                granted = job.get("permissions", caller.get("permissions") or {})
                called = yaml.safe_load((REPO / uses[2:]).read_text())
                for asked in [called.get("permissions") or {}] + [j.get("permissions") or {} for j in called["jobs"].values()]:
                    for scope, level in asked.items():
                        self.assertLessEqual(rank[level], rank[granted.get(scope, "none")], f"{path.name}:{name} -> {uses}: {scope}")

    def test_the_documents_named_by_the_code_exist(self):
        tracked = subprocess.run(["git", "-C", str(REPO), "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, check=True).stdout.split("\n")
        for name in filter(None, tracked):
            path = REPO / name
            if path.suffix in (".md", ".yml", ".yaml", ".tf", ".j2", ".tfvars") and path.is_file():
                for document in re.findall(r"(?<![\w/.])((?:deploiment|terraform|ansible)/docs/[\w/.-]+\.md)", path.read_text()):
                    self.assertTrue((REPO / document).is_file(), f"{name} names {document}")

    def test_the_environment_secrets_of_a_called_workflow_are_named_by_its_caller(self):
        """They are EMPTY otherwise, without any error (seen on the first plan). Never `inherit` (MAIR-681)."""
        for path in sorted((REPO / ".github/workflows").glob("*.yml")):
            for name, job in yaml.safe_load(path.read_text())["jobs"].items():
                uses = str(job.get("uses", ""))
                if uses.startswith("./"):
                    text = (REPO / uses[2:]).read_text()
                    read = set(re.findall(r"secrets\.([A-Z_]+)", text))
                    declared = set((yaml.safe_load(text)[True]["workflow_call"] or {}).get("secrets") or {})
                    given = job.get("secrets") or {}
                    self.assertEqual((read, read), (declared, set(given)), f"{path.name}:{name} -> {uses}")
                    for secret, value in given.items():
                        self.assertEqual(value, "${{ secrets.%s }}" % secret)

    def test_the_terraform_pipeline_gets_its_two_reads(self):
        self.assertEqual(CI["jobs"]["terraform"]["permissions"], {"contents": "read", "packages": "read"})


class Layout(unittest.TestCase):
    def test_the_real_inventory_and_local_secrets_stay_ignored(self):
        for path in ("ansible/inventory/hosts.yml", "ansible/secrets.yml", "deploiment/.env", "terraform/iam/terraform.tfstate",
                     "terraform/orgs/mairie360/envs/prod/.terraform/x", "ansible/logs/run.log"):
            with self.subTest(path):
                self.assertEqual(subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", path]).returncode, 0)
        for path in ("ansible/inventory/hosts.example.yml", "ansible/inventory/ci-mairie360.yml", "deploiment/charts/mairie360-stack/values.yaml"):
            with self.subTest(path):
                self.assertNotEqual(subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", "--no-index", path]).returncode, 0)

    def test_no_workflow_left_in_a_component(self):
        self.assertEqual([p for c in ("ansible", "deploiment", "terraform") for p in (REPO / c).glob(".github/**/*")], [])

    def test_no_sibling_checkout_of_the_former_repositories(self):
        """The three components are folders of one repository: `../Deploiment` no longer exists."""
        files = subprocess.run(["git", "-C", str(REPO), "ls-files", "*.sh", "*.py", "*.yml", "*.yaml", "*.j2"],
                               capture_output=True, text=True, check=True).stdout.split()
        allowed = {"ansible/roles/k8s_instance_secrets/defaults/main.yml",  # environments not cut over yet
                   "tests/test_changed_components.py"}
        found = [f for f in files if f not in allowed and (REPO / f).is_file()
                 and any(s in line for s in ("../Deploiment", "/opt/Deploiment", "../ansible/") for line in (REPO / f).read_text().splitlines()
                         if not line.lstrip().startswith("#"))]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
