# MAIR-637: read by ansible/scripts/inventory-from-terraform.py, with the same
# output of every envs/<env>/ root: it writes the gitignored inventory/hosts.yml.
# Keys are the Ansible host names; the public addresses never get committed.
output "ansible_hosts" {
  description = "Ansible host name => group role, env and public address of its machine."
  value = {
    "${var.org_id}-argocd" = {
      group       = "${replace(var.org_id, "-", "_")}_argocd"
      env_name    = null
      public_ipv4 = module.argocd.public_ipv4
    }
  }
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
