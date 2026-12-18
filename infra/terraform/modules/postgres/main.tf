variable "name" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "subnet_id" { type = string }
variable "virtual_network_id" { type = string }
variable "key_vault_id" { type = string }
variable "administrator_login" { type = string }
variable "postgresql_version" { type = string }
variable "tags" { type = map(string) }

resource "random_password" "admin" {
  length  = 32
  special = true
}
resource "random_password" "app" {
  length  = 32
  special = true
}
resource "azurerm_private_dns_zone" "this" {
  name                = "private.postgres.database.azure.com"
  resource_group_name = var.resource_group_name
  tags                = var.tags
}
resource "azurerm_private_dns_zone_virtual_network_link" "this" {
  name                  = "postgres-vnet-link"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.this.name
  virtual_network_id    = var.virtual_network_id
  registration_enabled  = false
  tags                  = var.tags
}
resource "azurerm_postgresql_flexible_server" "this" {
  name                          = var.name
  location                      = var.location
  resource_group_name           = var.resource_group_name
  version                       = var.postgresql_version
  delegated_subnet_id           = var.subnet_id
  private_dns_zone_id           = azurerm_private_dns_zone.this.id
  public_network_access_enabled = false
  administrator_login           = var.administrator_login
  administrator_password        = random_password.admin.result
  zone                          = "2"
  sku_name                      = "B_Standard_B1ms"
  storage_mb                    = 32768
  backup_retention_days         = 7
  auto_grow_enabled             = true
  tags                          = var.tags
  depends_on                    = [azurerm_private_dns_zone_virtual_network_link.this]
}
resource "azurerm_postgresql_flexible_server_database" "this" {
  name      = "shop"
  server_id = azurerm_postgresql_flexible_server.this.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}
resource "azurerm_key_vault_secret" "admin_password" {
  name         = "postgres-admin-password"
  value        = random_password.admin.result
  key_vault_id = var.key_vault_id
}
resource "azurerm_key_vault_secret" "app_password" {
  name         = "postgres-app-password"
  value        = random_password.app.result
  key_vault_id = var.key_vault_id
}

output "fqdn" { value = azurerm_postgresql_flexible_server.this.fqdn }
output "database_name" { value = azurerm_postgresql_flexible_server_database.this.name }
output "admin_password_secret_name" { value = azurerm_key_vault_secret.admin_password.name }
output "app_password_secret_name" { value = azurerm_key_vault_secret.app_password.name }

