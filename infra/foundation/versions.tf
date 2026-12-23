terraform {
  required_version = "~> 1.17.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "5.16.0"
    }
  }
}

provider "azurerm" {
  features {}

  # The team identity is limited to one resource group
  resource_provider_registrations = "none"

  # Use Entra ID instead of storage account keys
  storage_use_azuread = true
}
