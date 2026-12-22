# One environment of the group (MAIR-1410), from its real terraform.tfvars. The
# same file in every envs/<env>/ (tests/test_env_roots.py). Provider mocked: a
# mocked provider cannot import, so the runs drop what is adopted.
variables {
  imported_machine    = null
  adopt_existing      = false
  ssh_bootstrap_cidrs = []
}

mock_provider "scaleway" {
  mock_resource "scaleway_secret" {
    defaults = {
      id = "fr-par/11111111-1111-1111-1111-111111111111"
    }
  }
  mock_resource "scaleway_instance_ip" {
    defaults = {
      id      = "fr-par-1/33333333-3333-3333-3333-333333333333"
      address = "192.0.2.10"
    }
  }
  mock_resource "scaleway_instance_server" {
    defaults = {
      id = "fr-par-1/44444444-4444-4444-4444-444444444444"
    }
  }
  mock_resource "scaleway_instance_security_group" {
    defaults = {
      id = "fr-par-1/55555555-5555-5555-5555-555555555555"
    }
  }
}

run "machine_vault_and_host_of_this_environment_only" {
  command = apply

  assert {
    condition     = output.instance.vault_path == "/mairie360/${var.env_name}" && length(output.instance.vault_secret_ids) == 9
    error_message = "The vault path is /mairie360/<env>, as role k8s_instance_secrets builds it, with its nine secrets (MAIR-1274)."
  }

  assert {
    condition     = output.ansible_hosts == { "mairie360-${var.env_name}" = { group = "mairie360_instances", env_name = var.env_name, public_ipv4 = "192.0.2.10" } }
    error_message = "One host, named and grouped as in the Ansible inventory (MAIR-637)."
  }

  assert {
    condition     = var.machine.type == "DEV1-M" && var.machine.root_volume_size_gb == 30
    error_message = "Every environment runs on DEV1-M (MAIR-1360) and keeps its 30 GB root volume (a volume can only grow)."
  }

  assert {
    condition     = output.instance.cockpit_metrics_url != "" && output.instance.backup_bucket == "mairie360-backups-${var.env_name}"
    error_message = "The ruler URL (MAIR-622) and the bucket names are those of this environment."
  }
}

run "ports" {
  command = apply

  assert {
    condition     = toset(module.instance.machine_security_group_rules) == toset(["TCP/80", "TCP/443", "ICMP/0"])
    error_message = "An instance opens the fronts only: SSH goes through WireGuard (MAIR-1297)."
  }
}

run "a_rebuild_opens_ssh_to_the_operator_only" {
  command = apply

  variables {
    ssh_bootstrap_cidrs = ["198.51.100.7/32"]
  }

  assert {
    condition     = [for r in module.instance.machine_security_group_rule_ranges : r if startswith(r, "TCP/22 ")] == ["TCP/22 from 198.51.100.7/32"]
    error_message = "During a rebuild the machine accepts SSH from the operator's address only."
  }
}

run "names_follow_the_machine" {
  command = apply

  assert {
    condition     = length(output.hostnames) == 9 && output.hostnames["login"] == "login.${var.env_name}.mairie360-eip.fr"
    error_message = "Every Ingress host is <host>.<env>.<zone>."
  }

  assert {
    condition     = contains(keys(scaleway_domain_record.machine), "*.${var.env_name}") && alltrue([for r in scaleway_domain_record.machine : r.data == "192.0.2.10"])
    error_message = "The env apex and wildcard follow the machine."
  }
}

run "no_record_while_the_zone_is_elsewhere" {
  command = plan

  variables {
    dns_zone = null
  }

  # What the previous runs created is not planned here: a state of its own.
  state_key = "no_zone"

  assert {
    condition     = output.hostnames == {} && length(scaleway_domain_record.machine) == 0
    error_message = "dns_zone null: no record."
  }
}

run "adopting_needs_the_machine_ids" {
  command   = plan
  state_key = "adopt"

  variables {
    adopt_existing = true
  }

  expect_failures = [var.adopt_existing]
}
