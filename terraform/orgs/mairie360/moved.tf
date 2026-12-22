# MAIR-1410: until infra-v1.0.0 this state held every environment too. They leave it
# together, without anything being destroyed, and envs/<env>/ imports them
# (docs/state-split.md). These blocks do nothing once applied: keep them, they
# also stop an old state from being planned as deletions.

removed {
  from = module.instance

  lifecycle {
    destroy = false
  }
}

removed {
  from = module.dns

  lifecycle {
    destroy = false
  }
}

# The records of the environments go, the hub's stays: `removed` cannot name one
# key of a resource, so the group's record moves to a name of its own first.
moved {
  from = scaleway_domain_record.machine["argocd-hub"]
  to   = scaleway_domain_record.group_machine["argocd-hub"]
}

removed {
  from = scaleway_domain_record.machine

  lifecycle {
    destroy = false
  }
}
