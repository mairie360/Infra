# MAIR-1297: SSH is not a public port of the platform's machines. ssh_cidrs opens
# 22 to the listed ranges only (an operator rebuilding a machine), never to the
# whole Internet. Provider mocked.
mock_provider "scaleway" {
  mock_resource "scaleway_instance_ip" {
    defaults = {
      id      = "fr-par-1/33333333-3333-3333-3333-333333333333"
      address = "192.0.2.10"
      prefix  = "2001:db8::/64"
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

variables {
  name                = "mairie360-prod"
  type                = "POP2-2C-8G"
  root_volume_size_gb = 30
  project_id          = "00000000-0000-0000-0000-000000000000"
  public_ports        = { tcp = [80, 443] }
}

run "no_ssh_rule_by_default" {
  command = apply

  assert {
    condition     = length([for r in output.security_group_rules : r if r == "TCP/22"]) == 0
    error_message = "Without ssh_cidrs no rule opens 22."
  }
}

run "ssh_only_from_the_listed_ranges" {
  command = apply

  variables {
    ssh_cidrs = ["198.51.100.7/32"]
  }

  assert {
    condition     = [for r in output.security_group_rule_ranges : r if startswith(r, "TCP/22 ")] == ["TCP/22 from 198.51.100.7/32"]
    error_message = "22 is open to the listed range only."
  }
}

run "the_whole_internet_is_refused" {
  command = plan

  variables {
    ssh_cidrs = ["0.0.0.0/0"]
  }

  expect_failures = [var.ssh_cidrs]
}

run "an_ipv6_wildcard_is_refused" {
  command = plan

  variables {
    ssh_cidrs = ["::/0"]
  }

  expect_failures = [var.ssh_cidrs]
}
