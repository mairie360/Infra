variable "org_id" {
  description = "Group id (org_id of the Ansible inventory, prefix of the vault paths)."
  type        = string
  default     = "mairie360"
}

variable "env_name" {
  description = "Environment (env_name of the Ansible inventory), the name of this folder."
  type        = string
}

variable "project_id" {
  description = "Scaleway project of the group."
  type        = string
}

variable "machine" {
  description = "Machine of the instance: a tier (small, medium, large, modules/instance) or an explicit type and volume size."
  type = object({
    tier                = optional(string)
    type                = optional(string)
    root_volume_size_gb = optional(number)
    name                = optional(string)
  })
}

variable "front_origins" {
  description = "Fronts allowed to PUT files to the e-learning bucket."
  type        = list(string)
  default     = []
}

variable "dns_zone" {
  description = "Zone of the public names in Scaleway Domains. null = the names are managed elsewhere."
  type        = string
  default     = null
}

variable "machine_records" {
  description = "Names of dns_zone that follow the machine besides <host>.<env> (env apex, wildcards): no address is written here."
  type        = set(string)
  default     = []
}

variable "ssh_bootstrap_cidrs" {
  description = "Ranges allowed on SSH (22) besides the WireGuard tunnel. Empty: SSH only goes through the tunnel (ansible/). Set an operator's /32 only while it rebuilds the machine without a tunnel yet, then empty it again."
  type        = list(string)
  default     = []
}

variable "imported_machine" {
  description = "Machine made before Terraform: ids to import (MAIR-637). null = Terraform creates it."
  type = object({
    server_id = string
    ipv4_id   = string
    ipv6_id   = string
    zone      = optional(string, "fr-par-1")
  })
  default = null
}

variable "adopt_existing" {
  description = "Import every resource of the environment that already exists, found by name (imports.tf): true while it leaves the former single state of the group (MAIR-1410), false once its own state holds it, and for a new environment."
  type        = bool
  default     = false

  validation {
    condition     = !var.adopt_existing || var.imported_machine != null
    error_message = "adopt_existing needs imported_machine: an environment that exists has a machine."
  }
}

variable "adopt_pending" {
  description = "Also import the records, the templates bucket and its keys, and the logs source: true only when they were applied in the former single state before the split (docs/state-split.md). When false, the first apply creates them."
  type        = bool
  default     = false
}
