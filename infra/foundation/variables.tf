variable "resource_group_name" {
  type        = string
  description = "Existing resource group of the team"
  default     = "rg-myteam"
}

variable "team_slug" {
  type        = string
  description = "Short team name used in resource names"
  default     = "myteam"

  validation {
    condition     = can(regex("^[a-z0-9]{3,12}$", var.team_slug))
    error_message = "Use 3 to 12 lowercase letters or digits."
  }
}
