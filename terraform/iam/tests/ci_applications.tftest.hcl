# MAIR-803: the IAM applications of the CI and their rights. No Scaleway
# account used: the provider is mocked.
mock_provider "scaleway" {
  # Project of the attack source (campaigns.tf).
  mock_resource "scaleway_account_project" {
    defaults = {
      id = "99999999-9999-9999-9999-999999999999"
    }
  }
  mock_resource "scaleway_iam_application" {
    defaults = {
      id = "22222222-2222-2222-2222-222222222222"
    }
  }
}

variables {
  project_id = "00000000-0000-0000-0000-000000000000"
}

run "three_ci_applications" {
  command = apply

  assert {
    condition     = toset(keys(scaleway_iam_application.ci)) == toset(["ci-terraform-plan", "ci-terraform-apply", "ci-ansible"])
    error_message = "One application per workflow: plan, apply, ansible."
  }

  assert {
    condition     = alltrue([for k, p in scaleway_iam_policy.ci : p.application_id == scaleway_iam_application.ci[k].id])
    error_message = "Each policy belongs to its own application."
  }
}

run "every_rule_is_limited_to_the_project" {
  command = apply

  assert {
    condition = alltrue([
      for p in scaleway_iam_policy.ci : alltrue([
        for r in p.rule : length(r.project_ids) == 1 && one(r.project_ids) == var.project_id
      ])
    ])
    error_message = "Every CI rule is limited to the group's project (organization-wide sets are IAM ones, refused below)."
  }
}

run "no_ci_key_can_manage_iam_or_delete" {
  command = apply

  assert {
    condition = alltrue([
      for name, p in scaleway_iam_policy.ci : alltrue([
        for r in p.rule : alltrue([
          # ObservabilityFullAccess: Cockpit has no write set below full access.
          # ObjectStorageObjectsDelete of the apply key: release of the state
          # lock, bounded by the bucket policies to mairie360-tfstate/*.tflock.
          for s in r.permission_set_names : !startswith(s, "IAM")
          && (!endswith(s, "Delete") || (name == "ci-terraform-apply" && s == "ObjectStorageObjectsDelete"))
          && (!endswith(s, "FullAccess") || s == "ObservabilityFullAccess")
        ])
      ])
    ])
    error_message = "A CI key never gets IAM rights, a Delete set (but the apply key's state lock release) or a FullAccess set."
  }
}

run "plan_key_is_read_only" {
  command = apply

  assert {
    condition = alltrue([
      for r in scaleway_iam_policy.ci["ci-terraform-plan"].rule : alltrue([
        for s in r.permission_set_names : can(regex("(ReadOnly|Read|List)$", s))
      ])
    ])
    error_message = "The key of pull request plans only reads."
  }
}

run "only_ansible_reads_secret_values" {
  command = apply

  assert {
    condition = toset([
      for k, p in scaleway_iam_policy.ci : k
      if anytrue([for r in p.rule : contains(r.permission_set_names, "SecretManagerSecretAccess")])
    ]) == toset(["ci-ansible"])
    error_message = "Only the Ansible key reads secret values; Terraform never needs them."
  }
}

run "refuses_a_project_that_is_not_a_uuid" {
  command = plan

  variables {
    project_id = "mairie360"
  }

  expect_failures = [var.project_id]
}

# MAIR-637: the apply key manages machines but can never delete one.
run "apply_key_manages_machines_without_delete" {
  command = apply

  assert {
    condition = alltrue([
      for s in ["InstancesServerWrite", "InstancesServerCreate", "InstancesIpWrite"] :
      contains(one(scaleway_iam_policy.ci["ci-terraform-apply"].rule).permission_set_names, s)
    ])
    error_message = "The apply key creates and updates machines and their IPs."
  }

  # A server type change stops then starts the server: the Apply of the dev
  # machine to DEV1-M failed with "insufficient permissions: stop servers".
  assert {
    condition = alltrue([
      for s in ["InstancesServerStop", "InstancesServerStart"] :
      contains(one(scaleway_iam_policy.ci["ci-terraform-apply"].rule).permission_set_names, s)
    ])
    error_message = "The apply key stops and starts machines to change their type."
  }

  assert {
    condition = alltrue([
      for s in one(scaleway_iam_policy.ci["ci-terraform-apply"].rule).permission_set_names :
      !startswith(s, "Instances") || !can(regex("(Delete|Snapshot|Image(Create|Write)|SerialConsole)", s))
    ])
    error_message = "No machine, IP or volume deletion, snapshot, image change or console access for the CI."
  }

  # Updating a server (e.g. attaching its security group) lists its private
  # network interfaces: the first CI apply of the security groups failed with
  # "insufficient permissions: list private_network_interface".
  assert {
    condition = alltrue([
      for s in ["InstancesPrivateNetworkInterfaceList", "InstancesPrivateNetworkInterfaceRead"] :
      contains(one(scaleway_iam_policy.ci["ci-terraform-apply"].rule).permission_set_names, s)
    ])
    error_message = "The apply key reads the private network interfaces of the machines it updates."
  }

  assert {
    condition     = contains(one(scaleway_iam_policy.ci["ci-terraform-plan"].rule).permission_set_names, "InstancesReadOnly")
    error_message = "The plan key reads the machines it plans."
  }

  # The machines' volumes are Block Storage ones, which InstancesReadOnly does not cover: the first CI plan failed with "insufficient permissions: read volume".
  assert {
    condition     = alltrue([for k in ["ci-terraform-plan", "ci-terraform-apply"] : contains(one(scaleway_iam_policy.ci[k].rule).permission_set_names, "BlockStorageReadOnly")])
    error_message = "The plan and apply keys read the Block Storage volumes of the machines."
  }

  # Once dns_zone is set, every plan and apply refreshes the DNS records; the
  # Domains and Block Storage write sets are full access, so the CI only reads.
  assert {
    condition = alltrue([for k in ["ci-terraform-plan", "ci-terraform-apply"] :
      contains(one(scaleway_iam_policy.ci[k].rule).permission_set_names, "DomainsDNSReadOnly")
      && !contains(one(scaleway_iam_policy.ci[k].rule).permission_set_names, "DomainsDNSFullAccess")
      && !contains(one(scaleway_iam_policy.ci[k].rule).permission_set_names, "BlockStorageFullAccess")
    ])
    error_message = "The CI keys read the DNS records and never write DNS or Block Storage."
  }
}

# MAIR-618: the apply key creates the locked backup buckets, never deletes one.
run "apply_key_creates_buckets_without_delete" {
  command = apply

  assert {
    condition     = contains(one(scaleway_iam_policy.ci["ci-terraform-apply"].rule).permission_set_names, "ObjectStorageBucketsWrite")
    error_message = "The apply key creates buckets and their configuration."
  }

  assert {
    condition     = !contains(one(scaleway_iam_policy.ci["ci-terraform-apply"].rule).permission_set_names, "ObjectStorageBucketsDelete")
    error_message = "No CI key deletes a bucket."
  }
}

# MAIR-620: Cockpit full access is the one exception, for the apply key only.
run "only_the_apply_key_gets_cockpit_full_access" {
  command = apply

  assert {
    condition = alltrue([
      for k, p in scaleway_iam_policy.ci : k == "ci-terraform-apply" || alltrue([
        for r in p.rule : !contains(r.permission_set_names, "ObservabilityFullAccess")
      ])
    ])
    error_message = "Only the approved apply manages Cockpit."
  }
}

# Scaleway IAM only accepts tags matching ^[a-zA-Z0-9._\-/=+@ ]+$ (no ":", unlike the Secret Manager
# ones): the first real apply failed on "managed-by:terraform".
run "iam_tags_follow_the_scaleway_iam_pattern" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for r in concat(values(scaleway_iam_application.ci), values(scaleway_iam_policy.ci), values(scaleway_iam_application.bucket), values(scaleway_iam_policy.bucket)) :
      [for t in r.tags : can(regex("^[a-zA-Z0-9._/=+@ -]+$", t))]
    ]))
    error_message = "An IAM tag only holds letters, digits and . _ - / = + @ and spaces."
  }
}
