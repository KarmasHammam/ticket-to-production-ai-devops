terraform {
  backend "azurerm" {
    storage_account_name = "stmyteam000000"
    container_name       = "tfstate"
    key                  = "foundation.tfstate"

    # Entra ID access: no storage key is used
    use_azuread_auth = true
  }
}
