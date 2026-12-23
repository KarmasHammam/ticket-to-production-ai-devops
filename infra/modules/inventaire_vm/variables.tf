variable "instance_id" {
  type        = string
  description = "inv-t<task> for a delivered instance, inv-e<n> for a disposable trial"

  validation {
    condition     = can(regex("^inv-[te][1-9][0-9]{0,8}$", var.instance_id))
    error_message = "Expected inv-t<number> or inv-e<number>."
  }
}

variable "resource_group_name" {
  type = string
}

variable "location" {
  type = string
}

variable "admin_cidr" {
  type        = string
  description = "Only address allowed to use SSH"

  validation {
    condition     = can(cidrhost(var.admin_cidr, 0)) && can(regex("^[0-9.]+/32$", var.admin_cidr)) && var.admin_cidr != "0.0.0.0/32"
    error_message = "Expected a single IPv4 address such as 203.0.113.10/32."
  }
}

variable "ssh_public_key" {
  type        = string
  description = "Public key only, never the private key"

  validation {
    condition     = startswith(var.ssh_public_key, "ssh-ed25519 ")
    error_message = "Expected an ssh-ed25519 public key."
  }
}

variable "image_version" {
  type        = string
  description = "Pinned Ubuntu 24.04 image version"

  validation {
    condition     = can(regex("^[0-9]+[.][0-9]+[.][0-9]+$", var.image_version))
    error_message = "Pin an exact version, latest is not allowed."
  }
}

variable "request_id" {
  type = string
}

variable "deployment_id" {
  type = string
}

variable "team" {
  type = string
}

variable "release_id" {
  type = string
}

variable "verified_at" {
  type        = string
  description = "Set only after the deployed application passed its checks"
  default     = null
}
