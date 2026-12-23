output "storage_account_name" {
  value = azurerm_storage_account.state.name
}

output "state_container_name" {
  value = azurerm_storage_container.state.name
}

output "key_vault_name" {
  value = azurerm_key_vault.team.name
}
