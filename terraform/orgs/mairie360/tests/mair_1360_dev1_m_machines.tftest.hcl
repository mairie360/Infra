# MAIR-1360: dev, then staging, then prod run the 4 GB trial machine on the
# same volume, one environment at a time.
variables {
  imported_machines    = {}
  import_alert_manager = false
}

mock_provider "scaleway" {
  mock_resource "scaleway_secret" {
    defaults = {
      id = "fr-par/11111111-1111-1111-1111-111111111111"
    }
  }
  mock_resource "scaleway_instance_ip" {
    defaults = {
      id      = "fr-par-1/33333333-3333-3333-3333-333333333333"
      address = "192.0.2.10"
    }
  }
  mock_resource "scaleway_instance_server" {
    defaults = {
      id = "fr-par-1/44444444-4444-4444-4444-444444444444"
    }
  }
}

# The type a machine entry resolves to, and the in-place resize, are tested in
# modules/instance (mair_635_tiers) and modules/machine (machine).
run "dev_on_dev1_m" {
  command = plan

  assert {
    condition     = var.instances["dev"].machine.type == "DEV1-M" && var.instances["dev"].machine.root_volume_size_gb == 30
    error_message = "dev runs on DEV1-M (4 GB trial) and keeps its 30 GB root volume (a volume can only grow)."
  }
}

run "staging_on_dev1_m" {
  command = plan

  assert {
    condition     = var.instances["staging"].machine.type == "DEV1-M" && var.instances["staging"].machine.root_volume_size_gb == 30
    error_message = "staging runs on DEV1-M (4 GB trial) and keeps its 30 GB root volume (a volume can only grow)."
  }
}

run "prod_on_dev1_m" {
  command = plan

  assert {
    condition     = var.instances["prod"].machine.type == "DEV1-M" && var.instances["prod"].machine.root_volume_size_gb == 30
    error_message = "prod runs on DEV1-M (4 GB, checked on staging first) and keeps its 30 GB root volume (a volume can only grow)."
  }
}
