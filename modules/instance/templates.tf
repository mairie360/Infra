# Document templates bucket of the instance (MAIR-1274, epic MAIR-1263): the
# bundle of Typst templates mairie360-api renders its PDF documents with
# (templates/bundle.tar.gz). Only the publication CI of mairie360/Templates
# writes it, with its own key; the API reads it with a read-only key (iam/,
# bucket policy). Nobody writes it by hand.
#
# Versioned: every publication adds a version of the bundle, so a bad one can
# be undone by restoring the previous version (or by publishing the previous
# release again). Old versions are kept a year: the bundle is small.

resource "scaleway_object_bucket" "templates" {
  name       = module.naming.buckets.templates
  project_id = var.project_id
  region     = var.region
  tags = {
    managed-by = "terraform"
    purpose    = "document-templates"
    org        = var.org_id
    env        = var.env_name
  }

  versioning {
    enabled = true
  }

  lifecycle_rule {
    id      = "purge-old-versions"
    enabled = true
    noncurrent_version_expiration {
      noncurrent_days = 365
    }
    abort_incomplete_multipart_upload_days = 1
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "scaleway_object_bucket_acl" "templates" {
  bucket     = scaleway_object_bucket.templates.id
  project_id = var.project_id
  acl        = "private"

  lifecycle {
    prevent_destroy = true
  }
}
