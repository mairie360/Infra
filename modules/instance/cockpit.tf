# Cockpit data sources of the instance (MAIR-620, logs MAIR-1361): its OpenTelemetry Collector
# (Deploiment charts/observability) pushes the APIs' traces, the pod
# metrics and the logs there, over OTLP/HTTP with the instance's Cockpit token (vault
# secret cockpit-token, issued by scripts/issue-cockpit-tokens.sh: a token
# made here would sit in the state). The push endpoints go into
# observability.cockpit.* of the Deploiment values (output cockpit_endpoints).

resource "scaleway_cockpit_source" "metrics" {
  name           = "${var.org_id}-${var.env_name}-metrics"
  type           = "metrics"
  retention_days = var.cockpit_retention_days.metrics
  project_id     = var.project_id
  region         = var.region

  lifecycle {
    prevent_destroy = true
  }
}

resource "scaleway_cockpit_source" "traces" {
  name           = "${var.org_id}-${var.env_name}-traces"
  type           = "traces"
  retention_days = var.cockpit_retention_days.traces
  project_id     = var.project_id
  region         = var.region

  lifecycle {
    prevent_destroy = true
  }
}

# MAIR-1361: the logs of the pods and of the machine (collected by MAIR-1362,
# masked by the collector before they leave). 30 days: the duration the
# GDPR decision of Cockpit's logs allows (compliance/<org>/retention.yaml
# technical_logs, MAIR-1363).
resource "scaleway_cockpit_source" "logs" {
  name           = "${var.org_id}-${var.env_name}-logs"
  type           = "logs"
  retention_days = var.cockpit_retention_days.logs
  project_id     = var.project_id
  region         = var.region

  lifecycle {
    prevent_destroy = true
  }
}
