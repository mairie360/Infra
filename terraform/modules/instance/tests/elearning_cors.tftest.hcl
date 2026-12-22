# The single front sends course files to the e-learning bucket through presigned
# PUT URLs: the bucket allows its origin only, PUT and GET only. Provider mocked.
mock_provider "scaleway" {
  mock_resource "scaleway_secret" {
    defaults = {
      id = "fr-par/11111111-1111-1111-1111-111111111111"
    }
  }
}

variables {
  org_id     = "mairie360"
  env_name   = "dev"
  project_id = "00000000-0000-0000-0000-000000000000"
  machine    = { type = "DEV1-M", root_volume_size_gb = 30 }
}

run "mair_1322_bucket_takes_the_presigned_puts_of_the_front_only" {
  command = apply

  variables {
    front_origins = ["https://app.dev.mairie360-eip.fr"]
  }

  assert {
    condition     = length(scaleway_object_bucket.elearning.cors_rule) == 1
    error_message = "One CORS rule on the e-learning bucket."
  }

  assert {
    condition     = toset(scaleway_object_bucket.elearning.cors_rule[0].allowed_origins) == toset(["https://app.dev.mairie360-eip.fr"])
    error_message = "Only the origin of the front may send files."
  }

  assert {
    condition     = toset(scaleway_object_bucket.elearning.cors_rule[0].allowed_methods) == toset(["PUT", "GET"])
    error_message = "PUT (upload) and GET (download) only: never DELETE or POST."
  }

  assert {
    condition     = toset(scaleway_object_bucket.elearning.cors_rule[0].allowed_headers) == toset(["content-type"])
    error_message = "Only the signed Content-Type is a preflighted header (Content-Length is set by the browser)."
  }

  assert {
    condition     = scaleway_object_bucket_acl.elearning.acl == "private"
    error_message = "The bucket stays private: CORS does not open reads, the presigned URLs do."
  }
}

run "mair_1322_no_origin_means_no_cors_rule" {
  command = apply

  assert {
    condition     = length(scaleway_object_bucket.elearning.cors_rule) == 0
    error_message = "Without front origins the bucket answers no cross-origin request."
  }
}

run "mair_1322_an_origin_with_a_path_is_refused" {
  command = plan

  variables {
    front_origins = ["https://app.dev.mairie360-eip.fr/"]
  }

  expect_failures = [var.front_origins]
}
