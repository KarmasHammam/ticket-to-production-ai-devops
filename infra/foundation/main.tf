data "azurerm_client_config" "current" {}

data "azurerm_resource_group" "team" {
  name = var.resource_group_name
}

locals {
  # Stable suffix: globally unique names without a random value
  suffix = substr(sha256(data.azurerm_resource_group.team.id), 0, 6)

  tags = {
    team       = var.team_slug
    component  = "foundation"
    managed_by = "terraform"
  }
}

resource "azurerm_storage_account" "state" {
  name                = "st${var.team_slug}${local.suffix}"
  resource_group_name = data.azurerm_resource_group.team.name
  location            = data.azurerm_resource_group.team.location

  account_tier             = "Standard"
  account_replication_type = "LRS"

  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false

  blob_properties {
    versioning_enabled = true

    delete_retention_policy {
      days = 7
    }
  }

  tags = local.tags

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_storage_container" "state" {
  name                  = "tfstate"
  storage_account_id    = azurerm_storage_account.state.id
  container_access_type = "private"

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_key_vault" "team" {
  name                = "kv-${var.team_slug}-${local.suffix}"
  resource_group_name = data.azurerm_resource_group.team.name
  location            = data.azurerm_resource_group.team.location
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"

  # The team cannot assign roles, so access policies are used
  rbac_authorization_enabled = false
  soft_delete_retention_days = 7

  access_policy {
    tenant_id          = data.azurerm_client_config.current.tenant_id
    object_id          = data.azurerm_client_config.current.object_id
    secret_permissions = ["Get", "List", "Set", "Delete", "Recover"]
  }

  tags = local.tags

  lifecycle {
    prevent_destroy = true
  }
}
