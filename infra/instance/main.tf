data "azurerm_resource_group" "team" {
  name = var.resource_group_name
}

module "vm" {
  source = "../modules/inventaire_vm"

  instance_id         = var.instance_id
  resource_group_name = data.azurerm_resource_group.team.name
  location            = data.azurerm_resource_group.team.location
  admin_cidr          = var.admin_cidr
  ssh_public_key      = var.ssh_public_key
  image_version       = var.image_version
  request_id          = var.request_id
  deployment_id       = var.deployment_id
  release_id          = var.release_id
  team                = var.team
  verified_at         = var.verified_at
}
