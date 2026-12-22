output "instance" {
  description = "Vault path and secret ids (read by ansible/), buckets and Cockpit endpoints (deploiment/ values)."
  value = {
    vault_path       = module.instance.vault_path
    vault_secret_ids = module.instance.vault_secret_ids
    backup_bucket    = module.instance.backup_bucket
    elearning_bucket = module.instance.elearning_bucket
    # MAIR-1274: DOCUMENT_TEMPLATES_BUCKET of the deploiment/ values.
    templates_bucket = module.instance.templates_bucket
    # MAIR-620: observability.cockpit of the deploiment/ values.
    cockpit_endpoints = module.instance.cockpit_endpoints
    # MAIR-622: ruler of the instance's alert rules (alerts/instance/).
    cockpit_metrics_url = module.instance.cockpit_metrics_url
  }
}

# MAIR-637: read by ansible/scripts/inventory-from-terraform.py with the same
# output of the group root and of the other environments.
output "ansible_hosts" {
  description = "Ansible host name => group role, env and public address of the machine."
  value = {
    "${var.org_id}-${var.env_name}" = {
      group       = "${replace(var.org_id, "-", "_")}_instances"
      env_name    = var.env_name
      public_ipv4 = module.instance.machine.public_ipv4
    }
  }
}

output "hostnames" {
  description = "Public names of the instance (modules/dns); empty while dns_zone is null."
  value       = length(module.dns) == 0 ? {} : module.dns[0].hostnames
}
