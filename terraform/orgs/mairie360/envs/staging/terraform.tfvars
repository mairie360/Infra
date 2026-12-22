env_name   = "staging"
project_id = "716a44bd-7d6f-4940-87ca-711e62799cd0"

# Same 4 GB trial as dev, one environment at a time: staging first, prod
# once staging was checked (since 2026-12-07). The way back is the small
# tier (POP2-2C-8G is scarce: PLAY2-MICRO otherwise).
machine       = { type = "DEV1-M", root_volume_size_gb = 30 }
front_origins = ["https://app.staging.mairie360-eip.fr"]

# Names that follow the machine (no address written here).
dns_zone        = "mairie360-eip.fr"
machine_records = ["staging", "*.staging"]

# MAIR-637: machine made in the console, adopted on the first apply.
imported_machine = { server_id = "4d5bd565-a36d-4167-9439-aa845f6205ae", ipv4_id = "9540ab87-0d79-438c-9b97-98f5dbd64eb8", ipv6_id = "656bbe9a-eb43-48db-a32a-0137195510c1" }

# MAIR-1410: the resources come from the former single state of the group. Set to
# false once this root has been applied (docs/state-split.md).
adopt_existing = true
