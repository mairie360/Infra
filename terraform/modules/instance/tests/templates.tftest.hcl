# MAIR-1274: the document templates bucket of the instance, versioned and
# private, with its two vault secrets. Provider mocked.
mock_provider "scaleway" {
  mock_resource "scaleway_secret" {
    defaults = {
      id = "fr-par/11111111-1111-1111-1111-111111111111"
    }
  }
}

variables {
  org_id     = "mairie360"
  env_name   = "staging"
  project_id = "00000000-0000-0000-0000-000000000000"
  machine    = { type = "POP2-2C-8G", root_volume_size_gb = 30 }
}

run "mair_1274_templates_bucket_is_versioned_and_private" {
  command = apply

  assert {
    condition     = scaleway_object_bucket.templates.name == "mairie360-templates-staging" && output.templates_bucket == "mairie360-templates-staging"
    error_message = "One templates bucket per instance, <org>-templates-<env>."
  }

  assert {
    condition     = scaleway_object_bucket.templates.versioning[0].enabled
    error_message = "Versioned: a bad publication is undone by restoring the previous version of the bundle."
  }

  assert {
    condition     = scaleway_object_bucket.templates.lifecycle_rule[0].noncurrent_version_expiration[0].noncurrent_days >= 30
    error_message = "Previous versions stay long enough to roll back."
  }

  assert {
    condition     = scaleway_object_bucket_acl.templates.acl == "private"
    error_message = "The bundle is never public: the API and the CI reach it with their keys."
  }

  assert {
    condition     = length(scaleway_object_bucket.templates.cors_rule) == 0
    error_message = "No browser reaches the templates bucket: no CORS rule."
  }

  assert {
    condition     = contains(keys(scaleway_secret.vault), "templates-s3-key") && contains(keys(scaleway_secret.vault), "templates-publish-s3-key")
    error_message = "The read key of the API and the publication key of the CI each have their vault secret."
  }
}
