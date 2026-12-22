"""Operations from the CI (MAIR-803): python3 -m unittest tests/test_ops_runner.py -v

- the Operations workflow only runs from `main`, after approval, on the group's machine, and
  never runs the job's checkout there;
- the wrapper (roles/ops_runner/files/mairie360-ops) refuses anything but its operations and
  phases (MAIR-1407, MAIR-1408), runs origin/main or an infra-v* tag of it (MAIR-1371), and hands
  the sealed secrets.yaml over (git and local repositories, ansible-playbook and systemd-run stubbed);
- scripts/ops-secrets-commit.sh writes App_versions only when secrets.yaml changed;
- the CI inventories hold no public address and match role ops_runner.
"""

import importlib.util
import ipaddress
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
WRAPPER = REPO / "roles/ops_runner/files/mairie360-ops"
COMMIT_SCRIPT = REPO / "scripts/ops-secrets-commit.sh"
WORKFLOWS = REPO.parent / ".github/workflows"
ROLE_DEFAULTS = yaml.safe_load((REPO / "roles/ops_runner/defaults/main.yml").read_text())
GROUP_VARS = yaml.safe_load((REPO / "inventory/group_vars/all.yml").read_text())

SEALED = """apiVersion: v1
items:
  - apiVersion: bitnami.com/v1alpha1
    kind: SealedSecret
    spec: {encryptedData: {X: AgB%s}}
"""


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def make_repo(root, name, files):
    """A bare repository `name.git` whose main holds `files`."""
    work = root / f"{name}-src"
    work.mkdir()
    git("init", "-q", "-b", "main", cwd=work)
    for path, content in files.items():
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).write_text(content)
    git("add", "-A", cwd=work)
    git("commit", "-qm", "init", cwd=work)
    bare = root / f"{name}.git"
    git("clone", "-q", "--bare", str(work), str(bare))
    return work, bare


def load_workflow(name):
    data = yaml.safe_load((WORKFLOWS / name).read_text())
    data["on"] = data.pop(True, data.get("on"))
    return data


class Wrapper(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.infra_src, infra_bare = make_repo(self.root, "infra", {
            "ansible/inventory/ci-mairie360.yml": "all: {}\n",
            "ansible/playbooks/secrets.yml": "[]\n",
            "ansible/ansible.cfg": "[defaults]\n",
        })
        # ansible-playbook stub: logs its arguments and environment, and on secrets.yml writes
        # the secrets.yaml the role would fetch to sealed_secrets_dest.
        venv = self.root / "venv/bin"
        venv.mkdir(parents=True)
        self.log = self.root / "calls.log"
        stub = venv / "ansible-playbook"
        stub.write_text(f"""#!/usr/bin/env bash
{{ echo "ARGS $*"; echo "CWD $PWD"; echo "SCW_CONFIG_PATH=$SCW_CONFIG_PATH";
   echo "SCW_PROFILE=${{SCW_PROFILE-unset}}"; echo "SCW_SECRET_KEY=${{SCW_SECRET_KEY-}}";
   echo "ANSIBLE_CONFIG=$ANSIBLE_CONFIG"; echo "HEAD $(git rev-parse HEAD)"; }} >> {self.log}
for a in "$@"; do
  case "$a" in sealed_secrets_dest=*) d=${{a#sealed_secrets_dest=}} ;; esac
done
[ -z "${{d:-}}" ] || printf '%s' "$SEALED" > "$d"
exit "${{PLAYBOOK_EXIT:-0}}"
""")
        stub.chmod(0o755)
        # systemd-run stub: logs its options, then runs the command with ONLY the variables given
        # by --setenv (a transient unit inherits nothing) and its output in the file asked for.
        self.unit_log = self.root / "unit.log"
        systemd = self.root / "systemd-run"
        systemd.write_text(f"""#!/usr/bin/env bash
printf '%s\\n' "$@" > {self.unit_log}
vars=(); out=/dev/null
while [ $# -gt 0 ]; do
  case "$1" in
    --setenv=*) vars+=("${{1#--setenv=}}"); shift ;;
    -p) case "$2" in StandardOutput=append:*) out=${{2#StandardOutput=append:}} ;; WorkingDirectory=*) cd "${{2#WorkingDirectory=}}" ;; esac; shift 2 ;;
    --*) shift ;;
    *) break ;;
  esac
done
env -i "${{vars[@]}}" PLAYBOOK_EXIT="${{PLAYBOOK_EXIT:-0}}" "$@" >> "$out" 2>&1
""")
        systemd.chmod(0o755)
        self.site_vars = self.root / "site-vars.yml"
        self.config = self.root / "ops.env"
        group = subprocess.run(["id", "-gn"], capture_output=True, text=True, check=True).stdout.strip()
        user = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
        self.work = self.root / "work"
        self.out = self.root / "out"
        self.config.write_text(f"""OPS_ORG=mairie360
OPS_ENVS="dev staging prod"
OPS_INFRA_REPO={infra_bare}
OPS_SYSTEMD_RUN={systemd}
OPS_SITE_VARS={self.site_vars}
OPS_WORK_DIR={self.work}
OPS_OUT_DIR={self.out}
OPS_OUT_GROUP={group}
OPS_OUT_OWNER={user}
OPS_VENV={self.root / "venv"}
OPS_COLLECTIONS={self.root / "collections"}
""")
        self.bare = infra_bare

    def run_wrapper(self, *args, env=None):
        return subprocess.run(
            ["bash", str(WRAPPER), *args], capture_output=True, text=True,
            env={**os.environ, "MAIRIE360_OPS_CONFIG": str(self.config), "SCW_PROFILE": "operator",
                 "SEALED": SEALED % "1", **(env or {})},
        )

    def calls(self):
        return self.log.read_text() if self.log.exists() else ""

    def test_refuses_other_actions_groups_and_environments(self):
        for args in (["deploy", "mairie360", "dev"], ["secrets", "client-x", "dev"],
                     ["secrets", "mairie360", "preprod"], ["verify", "mairie360", "dev staging"],
                     ["secrets", "mairie360"], ["secrets", "mairie360", "group"], ["verify", "mairie360", "group"],
                     ["site", "mairie360", "dev"], ["secrets", "mairie360", "dev", "main", "x"]):
            result = self.run_wrapper(*args)
            self.assertEqual(result.returncode, 2, args)
        self.assertFalse(self.work.exists(), "nothing cloned before the arguments are checked")
        self.assertEqual(self.calls(), "")

    def test_secrets_seals_from_main_and_hands_secrets_yaml_over(self):
        result = self.run_wrapper("secrets", "mairie360", "dev", env={"SCW_SECRET_KEY": "k"})
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()
        self.assertIn("playbooks/secrets.yml --limit mairie360-dev", calls)
        self.assertIn(f"-i {self.work}/infra/ansible/inventory/ci-mairie360.yml", calls)
        self.assertIn("-e secrets_prompt=false", calls)
        self.assertIn(f"-e sealed_secrets_dest={self.work}/sealed/secrets.yaml", calls)
        self.assertIn("-e infra_checkout_version=main", calls)
        self.assertIn(f"-e legacy_backup_dir={self.work}/no-legacy-backup", calls)
        self.assertIn(f"CWD {self.work}/infra/ansible", calls)
        self.assertIn(f"ANSIBLE_CONFIG={self.work}/infra/ansible/ansible.cfg", calls)
        # Only the key passed by the job, never a CLI profile.
        self.assertIn("SCW_PROFILE=unset", calls)
        self.assertIn(f"SCW_CONFIG_PATH={self.work}/no-scw-config.yaml", calls)
        self.assertFalse((self.work / "no-scw-config.yaml").exists())
        self.assertIn("SCW_SECRET_KEY=k", calls)
        out = self.out / "mairie360-dev/secrets.yaml"
        self.assertEqual(out.read_text(), SEALED % "1")
        self.assertEqual(out.stat().st_mode & 0o777, 0o640)
        self.assertIn("mairie360/Infra at ", result.stdout)

    def test_runs_origin_main_whatever_the_clone_holds(self):
        self.assertEqual(self.run_wrapper("verify", "mairie360", "dev").returncode, 0)
        # A file left in the clone and a local edit are gone at the next run...
        clone = self.work / "infra/ansible"
        (clone / "playbooks/verify.yml").write_text("- hosts: all\n")
        (clone / "ansible.cfg").write_text("[defaults]\nvault_password_file = /tmp/x\n")
        # ...and a new commit on main is picked up.
        (self.infra_src / "NEW").write_text("1")
        git("add", "NEW", cwd=self.infra_src)
        git("commit", "-qm", "new", cwd=self.infra_src)
        git("push", "-q", str(self.bare), "main", cwd=self.infra_src)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.infra_src,
                              capture_output=True, text=True, check=True).stdout.strip()
        result = self.run_wrapper("verify", "mairie360", "staging")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((clone / "playbooks/verify.yml").exists())
        self.assertEqual((clone / "ansible.cfg").read_text(), "[defaults]\n")
        self.assertIn(f"HEAD {head}", self.calls().splitlines()[-1])
        self.assertIn(f"mairie360/Infra at {head}", result.stdout)

    def test_verify_targets_the_argocd_machine_and_the_instance(self):
        result = self.run_wrapper("verify", "mairie360", "prod")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("playbooks/verify.yml --limit mairie360_argocd:mairie360-prod", self.calls())

    def test_fails_when_main_has_no_ci_inventory(self):
        (self.config).write_text(self.config.read_text().replace("OPS_ORG=mairie360", "OPS_ORG=other"))
        result = self.run_wrapper("verify", "other", "dev")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no CI inventory", result.stderr)
        self.assertEqual(self.calls(), "")

    # --- MAIR-1371: a release runs the tag it promotes -------------------------------------

    def tag(self, name, branch="main", content="1"):
        git("checkout", "-q", "-B", branch, cwd=self.infra_src)
        (self.infra_src / name).write_text(content)
        git("add", "-A", cwd=self.infra_src)
        git("commit", "-qm", name, cwd=self.infra_src)
        git("tag", name, cwd=self.infra_src)
        git("push", "-q", str(self.bare), branch, name, cwd=self.infra_src)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.infra_src, capture_output=True, text=True, check=True).stdout.strip()
        git("checkout", "-q", "main", cwd=self.infra_src)
        return sha

    def test_runs_the_infra_tag_asked_for_not_the_head_of_main(self):
        sha = self.tag("infra-v1.0.0")
        self.tag("infra-v1.1.0")
        result = self.run_wrapper("verify", "mairie360", "staging", "infra-v1.0.0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"HEAD {sha}", self.calls())
        self.assertIn("-e infra_checkout_version=infra-v1.0.0", self.calls(), "the Argo CD machine checks the same version out")

    def test_refuses_any_other_ref(self):
        self.tag("v1.0.0")
        self.tag("infra-v9.0.0", branch="side")
        for ref in ("v1.0.0", "side", "HEAD", "infra-v1", "infra-v1.0.0-rc.1", "infra-v1.0.0^", "0" * 40, "--help"):
            self.assertEqual(self.run_wrapper("verify", "mairie360", "dev", ref).returncode, 2, ref)
        for ref, why in (("infra-v9.0.0", "not on main"), ("infra-v8.0.0", "does not exist")):
            result = self.run_wrapper("verify", "mairie360", "dev", ref)
            self.assertEqual(result.returncode, 1, ref)
            self.assertIn(why, result.stderr)
        self.assertEqual(self.calls(), "")

    def test_a_tag_deleted_on_the_remote_is_gone(self):
        self.tag("infra-v1.0.0")
        self.assertEqual(self.run_wrapper("verify", "mairie360", "dev", "infra-v1.0.0").returncode, 0)
        git("tag", "-d", "infra-v1.0.0", cwd=self.bare)
        self.assertEqual(self.run_wrapper("verify", "mairie360", "dev", "infra-v1.0.0").returncode, 1)

    # --- MAIR-1407, MAIR-1408: phases of site.yml -------------------------------------------

    def test_only_the_listed_phases(self):
        for env, phase in (("dev", "phase1"), ("dev", "phase7"), ("group", "phase3"), ("group", "phase4"), ("group", "phase6"),
                           ("group", "phase8"), ("group", "all"), ("group", "phase1,phase6"), ("dev", "phase3,phase1"),
                           ("group", ""), ("preprod", "phase3"), ("dev", "labels")):
            self.assertEqual(self.run_wrapper("site", "mairie360", env, phase).returncode, 2, (env, phase))
        self.assertEqual(self.calls(), "")

    def test_a_phase_runs_in_a_unit_of_its_own(self):
        for env, phase, limit in (("staging", "phase3", "mairie360_argocd:mairie360-staging"),
                                  *(("group", p, "mairie360_argocd:mairie360_instances") for p in ("phase1", "phase1b", "phase2", "phase5", "phase7"))):
            self.log.unlink(missing_ok=True)
            result = self.run_wrapper("site", "mairie360", env, phase, env={"SCW_SECRET_KEY": "hunter2"})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"playbooks/site.yml --diff --limit {limit} --tags {phase}", self.calls())
            self.assertIn("-e secrets_prompt=false", self.calls())
            unit = self.unit_log.read_text()
            for option in ("--unit=mairie360-ops-site", "--wait", "--collect"):
                self.assertIn(option, unit.splitlines())
            self.assertNotIn("hunter2", unit, "`systemctl show` prints the variables of a unit")
            self.assertIn("SCW_SECRET_KEY=\n", self.calls())

    def test_a_failed_phase_fails_the_run_and_says_what_to_do(self):
        result = self.run_wrapper("site", "mairie360", "group", "phase1", env={"PLAYBOOK_EXIT": "4"})
        self.assertEqual(result.returncode, 4)
        self.assertIn("from a workstation", result.stderr)

    def test_the_private_variables_of_the_machine_are_used_when_present(self):
        self.run_wrapper("site", "mairie360", "group", "phase1b")
        self.assertNotIn(f"@{self.site_vars}", self.calls())
        self.site_vars.write_text("wg_endpoint: 192.0.2.1\n")
        self.run_wrapper("site", "mairie360", "group", "phase1b")
        self.assertIn(f"-e @{self.site_vars}", self.calls())


class TeamPeers(unittest.TestCase):
    """MAIR-1408: phase1b from the CI keeps the team's peers it does not know."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("wg", REPO / "roles/wireguard/filter_plugins/wireguard.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cls.read = staticmethod(module.wireguard_team_peers)

    CONF = """[Interface]
PrivateKey = private=
# mairie360-dev
[Peer]
PublicKey = machine=
AllowedIPs = 10.10.0.11/32

# team: jane
[Peer]
PublicKey = jane=
AllowedIPs = 10.10.0.101/32
"""

    def test_reads_the_team_and_never_a_machine(self):
        self.assertEqual(self.read(self.CONF), [{"name": "jane", "public_key": "jane=", "wg_ip": "10.10.0.101"}])
        self.assertEqual(self.read(self.CONF.split("# team:")[0]), [])

    def test_an_unreadable_team_peer_stops_the_run(self):
        with self.assertRaises(ValueError):
            self.read(self.CONF.replace("AllowedIPs = 10.10.0.101/32", "AllowedIPs = 10.10.0.0/24"))

    def test_the_ci_inventory_keeps_them_and_never_reopens_ssh_on_the_hub(self):
        data = yaml.safe_load((REPO / "inventory/ci-mairie360.yml").read_text())["all"]
        self.assertIs(data["vars"]["wireguard_keep_team_peers"], True)
        hub = data["children"]["mairie360_argocd"]["hosts"]["mairie360-argocd"]
        self.assertEqual(hub["ansible_host"], hub["wg_ip"], "k8s_node opens public SSH on any other address")


class SecretsCommit(unittest.TestCase):
    TARGET = "envs/dev/secrets.yaml"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        _, self.bare = make_repo(self.root, "versions", {
            self.TARGET: SEALED % "old", "envs/dev/versions.yaml": "x\n", "envs/prod/versions.yaml": "x\n",
        })
        self.checkout = self.root / "checkout"
        git("clone", "-q", str(self.bare), str(self.checkout))

    def run_script(self, content, env_name="dev"):
        sealed = self.root / "secrets.yaml"
        sealed.write_text(content)
        return subprocess.run(["bash", str(COMMIT_SCRIPT), str(self.checkout), str(sealed)], capture_output=True, text=True,
                              env={**os.environ, "ORG": "mairie360", "ENV_NAME": env_name, "ACTOR": "someone"})

    def bare_git(self, *args):
        return subprocess.run(["git", *args], cwd=self.bare, capture_output=True, text=True, check=True).stdout

    def test_unchanged_secrets_give_no_commit(self):
        result = self.run_script(SEALED % "old")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unchanged", result.stdout)
        self.assertEqual(self.bare_git("rev-list", "--count", "main").strip(), "1")

    def test_new_secrets_are_one_commit_touching_only_their_environment(self):
        # main moved since the checkout: the commit goes on top.
        other = self.root / "other"
        git("clone", "-q", str(self.bare), str(other))
        (other / "envs/prod/versions.yaml").write_text("y\n")
        git("commit", "-qam", "prod", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)
        result = self.run_script(SEALED % "new")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.bare_git("show", f"main:{self.TARGET}"), SEALED % "new")
        self.assertEqual(self.bare_git("show", "main:envs/prod/versions.yaml"), "y\n")
        self.assertEqual(self.bare_git("show", "--name-only", "--format=%s", "main").split("\n\n"), ["chore(dev): seal secrets", self.TARGET + "\n"])

    def test_refuses_what_is_not_sealed_and_bad_names(self):
        self.assertEqual(self.run_script("password: hunter2\n").returncode, 1)
        self.assertEqual(self.run_script(SEALED % "x" + "  - kind: Secret\n    data: {}\n").returncode, 1)
        self.assertEqual(self.run_script(SEALED % "x", env_name="../prod").returncode, 2)
        self.assertEqual(self.run_script(SEALED % "x", env_name="staging").returncode, 1)
        self.assertEqual(self.bare_git("rev-list", "--count", "main").strip(), "1")


class OperationsWorkflow(unittest.TestCase):
    def setUp(self):
        self.wf = load_workflow("ops.yml")
        self.run_job = self.wf["jobs"]["run"]
        self.commit_job = self.wf["jobs"]["commit-secrets"]

    def test_manual_main_only_and_never_cancelled(self):
        self.assertEqual(list(self.wf["on"]), ["workflow_dispatch", "workflow_call"], "never on push or pull_request")
        self.assertEqual(self.run_job["if"], "github.ref == 'refs/heads/main'")
        self.assertIs(self.wf["concurrency"]["cancel-in-progress"], False)
        self.assertEqual(self.wf["permissions"], {"contents": "read"})

    def test_runs_after_approval_on_the_group_machine(self):
        self.assertEqual(self.run_job["needs"], "review", "the diff is shown before the approval")
        # The group holds prod: the reviewers of prod. No new environment name, which GitHub would
        # create without any reviewer.
        self.assertEqual(self.run_job["environment"], "ops-${{ inputs.org }}-${{ inputs.env == 'group' && 'prod' || inputs.env }}")
        self.assertIn("mairie360-ops-{0}", self.run_job["runs-on"])
        self.assertIn('"self-hosted"', self.run_job["runs-on"])

    def test_the_machine_job_runs_only_the_wrapper(self):
        steps = self.run_job["steps"]
        self.assertFalse(any("checkout" in str(s.get("uses", "")) for s in steps),
                         "no checkout: the job's code never runs on the machine")
        runs = [s["run"] for s in steps if "run" in s]
        self.assertEqual(len(runs), 1)
        commands = [line.strip() for line in runs[0].splitlines() if "sudo" in line]
        self.assertEqual(commands, ['sudo -n /usr/local/sbin/mairie360-ops site "$ORG" "$ENV_NAME" "$PHASE" "$REF"',
                                    'sudo -n /usr/local/sbin/mairie360-ops "$ACTION" "$ORG" "$ENV_NAME" "$REF"'])
        # Inputs reach the shell through the environment, never interpolated in the script.
        for step in steps:
            self.assertNotIn("${{", step.get("run", ""))

    def test_inputs_match_the_wrapper_and_the_ci_inventories(self):
        inputs = self.wf["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["action"]["options"], ["secrets", "verify", "site"])
        for org in inputs["org"]["options"]:
            inventory = yaml.safe_load((REPO / f"inventory/ci-{org}.yml").read_text())
            envs = {h["env_name"] for h in inventory["all"]["children"][f"{org.replace('-', '_')}_instances"]["hosts"].values()}
            self.assertLessEqual(set(inputs["env"]["options"]) - {"group"}, envs, org)
        # The phases offered are exactly those the wrapper accepts.
        wrapper = WRAPPER.read_text()
        accepted = set(re.findall(r"site/(?:group|[*])/(phase[a-z0-9]+)", wrapper))
        self.assertEqual(set(inputs["phase"]["options"]) - {"-"}, accepted)

    def test_versions_app_key_stays_off_the_machine(self):
        self.assertEqual(self.commit_job["runs-on"], "ubuntu-latest")
        self.assertEqual(self.commit_job["needs"], "run")
        self.assertNotIn("VERSIONS_APP", yaml.safe_dump(self.run_job))
        self.assertNotIn("SCW_", yaml.safe_dump(self.commit_job))
        self.assertIn("inputs.action == 'secrets'", self.commit_job["if"])

    def test_actions_pinned_and_checkouts_without_token(self):
        for name, job in self.wf["jobs"].items():
            for step in job["steps"]:
                uses = str(step.get("uses", ""))
                if uses:
                    self.assertRegex(uses, r"@[0-9a-f]{40}$", name)
                if uses.startswith("actions/checkout"):
                    # Only the checkout of App_versions that ops-secrets-commit.sh pushes from.
                    pushes = step["with"].get("path") == "app_versions"
                    self.assertIs(step["with"].get("persist-credentials"), pushes, name)


class CiInventory(unittest.TestCase):
    def test_ci_inventories_match_role_ops_runner(self):
        wg_subnet = ipaddress.ip_network(GROUP_VARS["wg_subnet"])
        paths = sorted((REPO / "inventory").glob("ci-*.yml"))
        self.assertTrue(paths)
        for path in paths:
            org = path.stem[len("ci-"):]
            group = org.replace("-", "_")
            data = yaml.safe_load(path.read_text())["all"]
            self.assertEqual(data["vars"]["ansible_user"], ROLE_DEFAULTS["ops_runner_instance_user"])
            self.assertEqual(data["vars"]["ansible_ssh_private_key_file"], ROLE_DEFAULTS["ops_runner_ssh_key"])
            argocd = data["children"][f"{group}_argocd"]["hosts"]
            self.assertEqual(len(argocd), 1)
            self.assertEqual(next(iter(argocd.values()))["ansible_connection"], "local")
            instances = data["children"][f"{group}_instances"]["hosts"]
            for name, host in instances.items():
                self.assertEqual(name, f"{org}-{host['env_name']}", "the wrapper limits to <org>-<env>")
                self.assertEqual(host["ansible_host"], host["wg_ip"], "over WireGuard only")
                self.assertIn(ipaddress.ip_address(host["wg_ip"]), wg_subnet)
                self.assertIn("instance_domain", host)
            self.assertEqual(len({h["env_name"] for h in instances.values()}), len(instances))

    def test_ci_inventory_domains_match_the_example_inventory(self):
        # The CI inventory once gave prod the apex mairie360-eip.fr while the instance (and
        # Deploiment's global.domain) is prod.mairie360-eip.fr: same hosts, same settings.
        example = yaml.safe_load((REPO / "inventory/hosts.example.yml").read_text())["all"]["children"]
        ci = yaml.safe_load((REPO / "inventory/ci-mairie360.yml").read_text())["all"]["children"]
        for name, host in ci["mairie360_instances"]["hosts"].items():
            ref = example["mairie360_instances"]["hosts"][name]
            for key in ("wg_ip", "env_name", "instance_domain", "ingress_controller"):
                self.assertEqual(host[key], ref[key], f"{name}.{key}")


if __name__ == "__main__":
    unittest.main()
