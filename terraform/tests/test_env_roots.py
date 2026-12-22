"""MAIR-1410: one Terraform root per environment, next to the root of the group.

python3 -m unittest discover -s tests

Every orgs/<org>/envs/<env>/ is the same code: only terraform.tfvars and the state
key differ, so an environment never drifts from the one it was promoted from.
"""

import pathlib
import re
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
ENVS = REPO / "orgs/mairie360/envs"
GROUP = REPO / "orgs/mairie360"
OWN = {"terraform.tfvars", "backend.tf"}


def files(root):
    return {str(p.relative_to(root)): p.read_text() for p in sorted(root.rglob("*"))
            if p.is_file() and ".terraform" not in p.relative_to(root).parts}


class EnvRoots(unittest.TestCase):
    def test_the_three_environments_are_the_same_code(self):
        roots = {p.name: files(p) for p in ENVS.iterdir() if p.is_dir()}
        self.assertEqual(set(roots), {"dev", "staging", "prod"})
        reference = roots["dev"]
        for env, content in roots.items():
            self.assertEqual(set(content), set(reference), env)
            for name in set(reference) - OWN:
                self.assertEqual(content[name], reference[name], f"{env}/{name} differs from dev/{name}")

    def test_each_root_has_its_own_state(self):
        keys = [re.search(r'key\s*=\s*"([^"]+)"', p.read_text()).group(1)
                for p in [GROUP / "backend.tf", *sorted(ENVS.glob("*/backend.tf"))]]
        self.assertEqual(keys, ["orgs/mairie360.tfstate"] + [f"orgs/mairie360/{e}.tfstate" for e in ("dev", "prod", "staging")])

    def test_each_root_is_named_after_its_environment(self):
        for path in ENVS.glob("*/terraform.tfvars"):
            self.assertRegex(path.read_text(), rf'(?m)^env_name\s*=\s*"{path.parent.name}"$')

    def test_the_group_and_the_environments_share_the_project(self):
        projects = {re.search(r'^project_id\s*=\s*"([^"]+)"', p.read_text(), re.M).group(1)
                    for p in [GROUP / "terraform.tfvars", *ENVS.glob("*/terraform.tfvars")]}
        self.assertEqual(len(projects), 1)

    def test_every_secret_and_host_of_the_modules_is_adopted(self):
        """Only what is listed is imported: a missing one would be created twice."""
        imports = (ENVS / "dev/imports.tf").read_text()
        body = re.search(r"adopted_secrets = toset\(concat\((.*?)\)\)", imports, re.S).group(1)
        module = (REPO / "modules/instance/main.tf").read_text()
        vault = re.search(r"vault_secrets = \{(.*?)\n  \}", module, re.S).group(1)
        self.assertEqual(set(re.findall(r'"([^"]+)"', body)), set(re.findall(r"^    ([a-z0-9-]+)\s*=", vault, re.M)))
        hosts = re.search(r"adopted_hosts\s*=.*?toset\(\[(.*?)\]\)", imports).group(1)
        default = re.search(r"default = \[(.*?)\]", (REPO / "modules/dns/variables.tf").read_text(), re.S).group(1)
        self.assertEqual(set(re.findall(r'"([^"]+)"', hosts)), set(re.findall(r'"([^"]+)"', default)))

    def test_what_was_never_applied_is_created_unless_asked_otherwise(self):
        """Infra#62: 71 resources of the single state were in the code and never applied; importing them failed."""
        for env in ("dev", "staging", "prod"):
            imports = (ENVS / env / "imports.tf").read_text()
            for resource in ("scaleway_object_bucket.templates", "scaleway_object_bucket_acl.templates"):
                self.assertRegex(imports, r"for_each = local\.pending\n\s+to\s+= module\.instance\." + re.escape(resource) + r"\n")
            self.assertIn("local.adopt_pending && var.dns_zone != null", imports)
            self.assertNotIn("adopt_pending", (ENVS / env / "terraform.tfvars").read_text())

    def test_every_resource_of_the_instance_module_is_imported(self):
        imports = (ENVS / "dev/imports.tf").read_text()
        for module, prefix in (("instance", "module.instance."), ("machine", "module.instance.module.machine.")):
            for path in (REPO / "modules" / module).glob("*.tf"):
                for kind, name in re.findall(r'^resource "([^"]+)" "([^"]+)"', path.read_text(), re.M):
                    self.assertRegex(imports, rf"to\s*=\s*{re.escape(prefix)}{kind}\.{name}\b", path.name)

    def test_the_group_forgets_the_environments_without_destroying_them(self):
        moved = (GROUP / "moved.tf").read_text()
        removed = re.findall(r"removed \{\n  from = (\S+)\n\n  lifecycle \{\n    destroy = (\w+)", moved)
        self.assertEqual(removed, [("module.instance", "false"), ("module.dns", "false"),
                                   ("scaleway_domain_record.machine", "false")])
        self.assertEqual(moved.count("removed {"), 3)


if __name__ == "__main__":
    unittest.main()
