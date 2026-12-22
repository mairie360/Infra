# Resources that existed before this state. An import block is a no-op once the
# resource is in the state.
#
# 1. The machine, made in the Scaleway console (MAIR-637): ids in imported_machine.
# 2. MAIR-1410: everything else, which left the single state of orgs/<org>/
#    (`removed` blocks there, nothing destroyed). The buckets are imported by name;
#    the other ids are not known here, so they are looked up by name, with data
#    sources that only exist while adopt_existing is true (docs/state-split.md).

module "naming" {
  source = "../../../../modules/naming"

  org_id   = var.org_id
  env_name = var.env_name
}

locals {
  machine = var.imported_machine == null ? {} : { this = var.imported_machine }
  adopt   = var.adopt_existing ? { this = true } : {}

  # In the code of the former single state, but never applied when it was split: created by the
  # first apply here, or imported when somebody applied them in the meantime.
  adopt_pending = var.adopt_existing && var.adopt_pending
  pending       = local.adopt_pending ? { this = true } : {}

  # Keys of vault_secrets in modules/instance (tests/test_env_roots.py).
  adopted_secrets = toset(concat(var.adopt_existing ? [
    "restic-password",
    "admin-password",
    "sealing-keys",
    "resend-api-key",
    "cockpit-token",
    "backup-s3-key",
    "elearning-s3-key",
    ] : [], local.adopt_pending ? [
    "templates-s3-key",
    "templates-publish-s3-key",
  ] : []))

  adopted_sources = var.adopt_existing ? toset(concat(["metrics", "traces"], local.adopt_pending ? ["logs"] : [])) : toset([])

  adopt_dns       = local.adopt_pending && var.dns_zone != null
  adopted_hosts   = local.adopt_dns ? toset(["login", "project", "calendar", "message", "dashboard", "settings", "elearning", "admin", "auth"]) : toset([])
  adopted_records = local.adopt_dns ? var.machine_records : toset([])

  # The S3 API is scoped by project: the id ends with it.
  bucket_ids = { for purpose, name in module.naming.buckets : purpose => "fr-par/${name}" }
}

import {
  for_each = local.machine
  to       = module.instance.module.machine.scaleway_instance_server.this
  id       = "${each.value.zone}/${each.value.server_id}"
}

import {
  for_each = local.machine
  to       = module.instance.module.machine.scaleway_instance_ip.v4
  id       = "${each.value.zone}/${each.value.ipv4_id}"
}

import {
  for_each = local.machine
  to       = module.instance.module.machine.scaleway_instance_ip.v6
  id       = "${each.value.zone}/${each.value.ipv6_id}"
}

data "scaleway_instance_security_group" "adopted" {
  for_each = local.adopt

  name       = "${var.org_id}-${var.env_name}"
  project_id = var.project_id
}

import {
  for_each = local.adopt
  to       = module.instance.module.machine.scaleway_instance_security_group.this[0]
  id       = data.scaleway_instance_security_group.adopted[each.key].id
}

data "scaleway_secret" "adopted" {
  for_each = local.adopted_secrets

  name       = each.key
  path       = module.naming.vault_path
  project_id = var.project_id
}

import {
  for_each = local.adopted_secrets
  to       = module.instance.scaleway_secret.vault[each.key]
  id       = data.scaleway_secret.adopted[each.key].id
}

data "scaleway_cockpit_source" "adopted" {
  for_each = local.adopted_sources

  name       = "${var.org_id}-${var.env_name}-${each.key}"
  type       = each.key
  project_id = var.project_id
}

import {
  for_each = { for k in local.adopted_sources : k => k if k == "metrics" }
  to       = module.instance.scaleway_cockpit_source.metrics
  id       = data.scaleway_cockpit_source.adopted[each.key].id
}

import {
  for_each = { for k in local.adopted_sources : k => k if k == "traces" }
  to       = module.instance.scaleway_cockpit_source.traces
  id       = data.scaleway_cockpit_source.adopted[each.key].id
}

import {
  for_each = { for k in local.adopted_sources : k => k if k == "logs" }
  to       = module.instance.scaleway_cockpit_source.logs
  id       = data.scaleway_cockpit_source.adopted[each.key].id
}

import {
  for_each = local.adopt
  to       = module.instance.scaleway_object_bucket.backup
  id       = "${local.bucket_ids.backup}@${var.project_id}"
}

import {
  for_each = local.adopt
  to       = module.instance.scaleway_object_bucket_lock_configuration.backup
  id       = "${local.bucket_ids.backup}@${var.project_id}"
}

import {
  for_each = local.adopt
  to       = module.instance.scaleway_object_bucket_acl.backup
  id       = "${local.bucket_ids.backup}/private@${var.project_id}"
}

import {
  for_each = local.adopt
  to       = module.instance.scaleway_object_bucket.elearning
  id       = "${local.bucket_ids.elearning}@${var.project_id}"
}

import {
  for_each = local.adopt
  to       = module.instance.scaleway_object_bucket_acl.elearning
  id       = "${local.bucket_ids.elearning}/private@${var.project_id}"
}

import {
  for_each = local.pending
  to       = module.instance.scaleway_object_bucket.templates
  id       = "${local.bucket_ids.templates}@${var.project_id}"
}

import {
  for_each = local.pending
  to       = module.instance.scaleway_object_bucket_acl.templates
  id       = "${local.bucket_ids.templates}/private@${var.project_id}"
}

# The records are looked up by their content, the address of the machine.
data "scaleway_instance_ip" "adopted" {
  for_each = local.adopt_dns ? local.machine : {}

  id = "${each.value.zone}/${each.value.ipv4_id}"
}

data "scaleway_domain_record" "adopted" {
  for_each = setunion([for host in local.adopted_hosts : "${host}.${var.env_name}"], local.adopted_records)

  dns_zone   = var.dns_zone
  name       = each.key
  type       = "A"
  data       = data.scaleway_instance_ip.adopted["this"].address
  project_id = var.project_id
}

import {
  for_each = local.adopted_hosts
  to       = module.dns[0].scaleway_domain_record.host[each.key]
  id       = data.scaleway_domain_record.adopted["${each.key}.${var.env_name}"].id
}

import {
  for_each = local.adopted_records
  to       = scaleway_domain_record.machine[each.key]
  id       = data.scaleway_domain_record.adopted[each.key].id
}
