env_name   = "dev"
project_id = "716a44bd-7d6f-4940-87ca-711e62799cd0"

# 4 GB trial (shared vCPU): does dev run on a quarter of the price? Type
# changed in place, root volume unchanged. The way back is the small tier,
# or PLAY2-MICRO while POP2-2C-8G is scarce.
machine       = { type = "DEV1-M", root_volume_size_gb = 30 }
front_origins = ["https://app.dev.mairie360-eip.fr"]

# Names that follow the machine (no address written here).
dns_zone        = "mairie360-eip.fr"
machine_records = ["dev", "*.dev"]

# MAIR-637: machine made in the console, adopted on the first apply.
imported_machine = { server_id = "c325d057-6eb3-490d-9b6e-1f87b5ed6b16", ipv4_id = "ca804b30-bc5d-4373-ac79-21008b7b891a", ipv6_id = "297d8394-263a-4474-a289-7d44d3c3bc3b" }

# MAIR-1410: the resources come from the former single state of the group. Set to
# false once this root has been applied (docs/state-split.md).
adopt_existing = true
