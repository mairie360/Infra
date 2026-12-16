# MAIR-1297: neither the Argo CD hub nor an instance opens SSH to the Internet;
# ssh_bootstrap_cidrs opens it to an operator's address during a rebuild only.
# The n8n machine (no WireGuard) keeps its public SSH. Provider mocked.
variables {
  imported_machines    = {}
  import_alert_manager = false
  ssh_bootstrap_cidrs  = []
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

run "no_public_ssh_on_the_hub_and_the_instances" {
  command = apply

  assert {
    condition     = !contains(module.argocd.security_group_rules, "TCP/22")
    error_message = "The Argo CD hub does not open 22: SSH goes through its WireGuard tunnel."
  }

  assert {
    condition     = alltrue([for env, m in module.instance : !contains(m.machine_security_group_rules, "TCP/22")])
    error_message = "No instance opens 22."
  }

  assert {
    condition     = contains(module.argocd.security_group_rules, "UDP/51820")
    error_message = "The hub keeps WireGuard open: it is the only way in."
  }
}

run "a_rebuild_opens_ssh_to_the_operator_only" {
  command = apply

  variables {
    ssh_bootstrap_cidrs = ["198.51.100.7/32"]
  }

  assert {
    condition     = [for r in module.argocd.security_group_rule_ranges : r if startswith(r, "TCP/22 ")] == ["TCP/22 from 198.51.100.7/32"]
    error_message = "During a rebuild the hub accepts SSH from the operator's address only."
  }

  assert {
    condition     = alltrue([for env, m in module.instance : [for r in m.machine_security_group_rule_ranges : r if startswith(r, "TCP/22 ")] == ["TCP/22 from 198.51.100.7/32"]])
    error_message = "So does every instance."
  }
}
