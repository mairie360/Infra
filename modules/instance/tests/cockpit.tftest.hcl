# MAIR-620: the Cockpit data sources of an instance and the endpoints its
# collector pushes to. Provider mocked.
mock_provider "scaleway" {
  mock_resource "scaleway_secret" {
    defaults = {
      id = "fr-par/11111111-1111-1111-1111-111111111111"
    }
  }
  # What Scaleway returns: push_url already holds a push path.
  mock_resource "scaleway_cockpit_source" {
    defaults = {
      push_url = "https://abcd.metrics.cockpit.fr-par.scw.cloud/api/v1/push"
      url      = "https://abcd.metrics.cockpit.fr-par.scw.cloud"
    }
  }
}

# A logs source's url (MAIR-1361).
override_resource {
  target = scaleway_cockpit_source.logs
  values = {
    push_url = "https://ijkl.logs.cockpit.fr-par.scw.cloud/loki/api/v1/push"
    url      = "https://ijkl.logs.cockpit.fr-par.scw.cloud"
  }
}

# A traces source's push_url ends with /otlp/v1/traces (file level: the
# sources are created by the first run).
override_resource {
  target = scaleway_cockpit_source.traces
  values = {
    push_url = "https://efgh.traces.cockpit.fr-par.scw.cloud/otlp/v1/traces"
    url      = "https://efgh.traces.cockpit.fr-par.scw.cloud"
  }
}

variables {
  org_id     = "mairie360"
  env_name   = "prod"
  project_id = "00000000-0000-0000-0000-000000000000"
  machine    = { type = "POP2-2C-8G", root_volume_size_gb = 30 }
}

run "metrics_and_traces_sources_per_instance" {
  command = apply

  assert {
    condition     = scaleway_cockpit_source.metrics.type == "metrics" && scaleway_cockpit_source.traces.type == "traces"
    error_message = "One metrics and one traces data source per instance."
  }

  assert {
    condition     = scaleway_cockpit_source.metrics.name == "mairie360-prod-metrics" && scaleway_cockpit_source.traces.name == "mairie360-prod-traces"
    error_message = "Sources are named <org>-<env>-<type>."
  }

  assert {
    condition     = scaleway_cockpit_source.metrics.retention_days == 31 && scaleway_cockpit_source.traces.retention_days == 7
    error_message = "Default retention: 31 days of metrics (backup alert looks 27 h back), 7 of traces."
  }
}

# The real push_url of a metrics source ends with /api/v1/push and the one of a
# traces source with /otlp/v1/traces: the endpoints are built from the base url,
# like the ones that push from the instances' collectors.
run "otlp_endpoints_for_the_collector" {
  command = apply

  assert {
    condition     = output.cockpit_endpoints.metricsEndpoint == "https://abcd.metrics.cockpit.fr-par.scw.cloud/otlp/v1/metrics"
    error_message = "metricsEndpoint is the source's base url + /otlp/v1/metrics, as charts/observability expects."
  }

  assert {
    condition     = output.cockpit_endpoints.tracesEndpoint == "https://efgh.traces.cockpit.fr-par.scw.cloud/otlp/v1/traces"
    error_message = "tracesEndpoint is the source's base url + /otlp/v1/traces, once."
  }
}

# MAIR-1361: a logs source per instance, kept 30 days, with its OTLP endpoint.
run "logs_source_per_instance" {
  command = apply

  assert {
    condition     = scaleway_cockpit_source.logs.type == "logs" && scaleway_cockpit_source.logs.name == "mairie360-prod-logs"
    error_message = "One logs data source per instance, named <org>-<env>-logs."
  }

  assert {
    condition     = scaleway_cockpit_source.logs.retention_days == 30
    error_message = "Logs are kept 30 days by default (technical_logs of the GDPR decision)."
  }

  assert {
    condition     = output.cockpit_endpoints.logsEndpoint == "https://ijkl.logs.cockpit.fr-par.scw.cloud/otlp/v1/logs"
    error_message = "logsEndpoint is the source's base url + /otlp/v1/logs, for Deploiment."
  }
}
