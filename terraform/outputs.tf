output "resource_group_name" {
  value = azurerm_resource_group.main.name
}

output "vm_name" {
  value = azurerm_linux_virtual_machine.app.name
}

output "public_ip_address" {
  value = azurerm_public_ip.main.ip_address
}

output "ssh_command" {
  value = "ssh ${var.vm_admin_username}@${azurerm_public_ip.main.ip_address}"
}

output "storage_account_name" {
  value = azurerm_storage_account.documents.name
}

output "document_container_name" {
  value = azurerm_storage_container.documents.name
}