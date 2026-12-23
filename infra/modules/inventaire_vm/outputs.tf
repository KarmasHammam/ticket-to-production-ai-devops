output "instance_id" {
  value = var.instance_id
}

output "vm_resource_id" {
  value = azurerm_linux_virtual_machine.this.id
}

output "public_ip" {
  value = azurerm_public_ip.this.ip_address
}

output "admin_username" {
  value = local.admin_username
}

output "verified_at" {
  value = var.verified_at
}
