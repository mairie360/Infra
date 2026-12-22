env_name   = "prod"
project_id = "716a44bd-7d6f-4940-87ca-711e62799cd0"

# Prod follows on 2026-12-15, before the first release of the merged
# platform (MAIR-1423). Its machine boots the pinned kernel with the kubelet
# graceful shutdown (ansible, MAIR-1366), so the stop/start of the type
# change stops Postgres cleanly.
machine       = { type = "DEV1-M", root_volume_size_gb = 30 }
front_origins = ["https://app.prod.mairie360-eip.fr"]

# Names that follow the machine (no address written here).
dns_zone        = "mairie360-eip.fr"
machine_records = ["*", "prod", "*.prod"]

# MAIR-637: machine made in the console, adopted on the first apply.
imported_machine = { server_id = "db2e6eae-3b69-4ef2-89fe-cdd090a8aa49", ipv4_id = "ffbebd24-b805-4a77-ae4b-2746fd355511", ipv6_id = "df461dfb-e807-4d2d-a383-b43de7e07f5b" }

# MAIR-1410: the resources come from the former single state of the group. Set to
# false once this root has been applied (docs/state-split.md).
adopt_existing = true
