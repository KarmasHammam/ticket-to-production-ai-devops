variable "instance_id" {
  type = string
}

variable "request_id" {
  type = string
}

variable "deployment_id" {
  type = string
}

variable "release_id" {
  type = string
}

variable "admin_cidr" {
  type = string
}

variable "ssh_public_key" {
  type = string
}

variable "verified_at" {
  type    = string
  default = null
}

variable "team" {
  type    = string
  default = "myteam"
}

variable "resource_group_name" {
  type    = string
  default = "rg-myteam"
}

variable "image_version" {
  type    = string
  default = "24.04.202612110"
}
