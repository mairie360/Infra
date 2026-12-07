# MAIR-1297: SSH is never a public port of an instance machine: it goes through
# the WireGuard tunnel of the group.
mock_provider "scaleway" {
  mock_resource "scaleway_secret" {
    defaults = {
      id = "fr-par/11111111-1111-1111-1111-111111111111"
    }
  }
}

variables {
  org_id     = "mairie360"
  env_name   = "prod"
  project_id = "00000000-0000-0000-0000-000000000000"
  machine    = { tier = "small" }
}


run "ssh_is_not_public_by_default" {
  command = plan

  assert {
    condition     = !contains(var.public_ports.tcp, 22)
    error_message = "An instance does not open 22 to the Internet."
  }
}

run "a_public_ssh_is_refused" {
  command = plan

  variables {
    public_ports = { tcp = [22, 80, 443] }
  }

  expect_failures = [var.public_ports]
}
