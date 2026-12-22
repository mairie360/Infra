# One environment of the group: its machine, vault secrets, buckets, Cockpit
# data sources and public names, in a state of its own. An apply of this root
# can touch nothing else (the group's own resources are in orgs/<org>/).
#
# Every orgs/<org>/envs/<env>/ holds the same files (tests/test_env_roots.py):
# only terraform.tfvars and the state key of backend.tf differ. Change them all
# together. A new environment is a copy with its own values.

module "instance" {
  source = "../../../../modules/instance"

  org_id     = var.org_id
  env_name   = var.env_name
  project_id = var.project_id
  machine    = var.machine
  ssh_cidrs  = var.ssh_bootstrap_cidrs

  front_origins = var.front_origins
}

# Public names of the instance: <host>.<env>.<dns_zone> (modules/dns), pointing
# to its machine. None while dns_zone is null.
module "dns" {
  source = "../../../../modules/dns"
  count  = var.dns_zone == null ? 0 : 1

  zone     = var.dns_zone
  env_name = var.env_name
  address  = module.instance.machine.public_ipv4
}

# Names that follow the machine besides <host>.<env>: env apex, wildcards.
resource "scaleway_domain_record" "machine" {
  for_each = var.dns_zone == null ? toset([]) : var.machine_records

  dns_zone = var.dns_zone
  name     = each.key
  type     = "A"
  data     = module.instance.machine.public_ipv4
  ttl      = 300

  lifecycle {
    prevent_destroy = true
  }
}
