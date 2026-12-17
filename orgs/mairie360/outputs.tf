output "instances" {
  description = "Per env: vault path and secret ids (read by mairie360/ansible), backup bucket (Deploiment values)."
  value = {
    for env, instance in module.instance : env => {
      vault_path       = instance.vault_path
      vault_secret_ids = instance.vault_secret_ids
      backup_bucket    = instance.backup_bucket
      elearning_bucket = instance.elearning_bucket
      # MAIR-1274: DOCUMENT_TEMPLATES_BUCKET of the Deploiment values.
      templates_bucket = instance.templates_bucket
      # MAIR-620: paste into observability.cockpit of the Deploiment values.
      cockpit_endpoints = instance.cockpit_endpoints
      # MAIR-622: ruler of the instance's alert rules (alerts/instance/).
      cockpit_metrics_url = instance.cockpit_metrics_url
    }
  }
}

# MAIR-637: read by scripts/inventory-from-terraform.py of mairie360/ansible,
# which writes the gitignored inventory/hosts.yml. Keys are the Ansible host
# names (<org>-argocd, <org>-<env>); the public addresses never get committed.
output "ansible_hosts" {
  description = "Ansible host name => group role, env and public address of its machine."
  value = merge(
    {
      "${var.org_id}-argocd" = {
        group       = "${replace(var.org_id, "-", "_")}_argocd"
        env_name    = null
        public_ipv4 = module.argocd.public_ipv4
      }
    },
    {
      for env, instance in module.instance : "${var.org_id}-${env}" => {
        group       = "${replace(var.org_id, "-", "_")}_instances"
        env_name    = env
        public_ipv4 = instance.machine.public_ipv4
      }
    },
  )
}

output "alert_manager_url" {
  description = "Cockpit alert manager of the group (MAIR-623)."
  value       = scaleway_cockpit_alert_manager.this.alert_manager_url
}

output "probes" {
  description = "External probe of the group (MAIR-621): push endpoint for role hub_probe, ruler URL, vault path of its token."
  value = {
    metrics_endpoint = "${trimsuffix(scaleway_cockpit_source.probes.url, "/")}/otlp/v1/metrics"
    metrics_url      = scaleway_cockpit_source.probes.url
    vault_path       = scaleway_secret.hub_cockpit_token.path
  }
}

output "n8n_machine" {
  description = "The n8n machine: server id and public addresses, null when the group has none. Not an Ansible host."
  value = length(module.n8n) == 0 ? null : {
    server_id   = module.n8n[0].server_id
    public_ipv4 = module.n8n[0].public_ipv4
    public_ipv6 = module.n8n[0].public_ipv6
  }
}

output "hostnames" {
  description = "Public names of each instance (modules/dns), by env; empty while dns_zone is null."
  value       = { for env, dns in module.dns : env => dns.hostnames }
}
