terraform {
  required_version = "~> 1.17.0"

  # The state key is given at init time: one state per instance
  backend "azurerm" {
    storage_account_name = "stmyteam000000"
    container_name       = "tfstate"
    use_azuread_auth     = true
  }

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "5.16.0"
    }
  }
}

provider "azurerm" {
  features {}

  resource_provider_registrations = "none"
  storage_use_azuread             = true
}
