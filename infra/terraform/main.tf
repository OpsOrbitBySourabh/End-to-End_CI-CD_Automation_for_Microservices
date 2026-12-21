resource "random_string" "suffix" {
  length  = 5
  lower   = true
  upper   = false
  numeric = true
  special = false
}

locals {
  resource_group       = "rg-${var.name_prefix}-${var.environment}"
  suffix               = random_string.suffix.result
  cluster_name         = "aks-${var.name_prefix}-${var.environment}-${local.suffix}"
  registry_name        = "${var.name_prefix}${var.environment}${local.suffix}"
  vault_name           = "kv-${var.name_prefix}-${var.environment}-${local.suffix}"
  postgres_admin_login = "pgadmin${local.suffix}"
  app_subjects = [
    "system:serviceaccount:shopping:catalog-api",
    "system:serviceaccount:shopping:orders-api",
    "system:serviceaccount:shopping:customers-api",
    "system:serviceaccount:shopping:inventory-api",
    "system:serviceaccount:shopping:notifications-api",
  ]
}

resource "azurerm_resource_group" "this" {
  name     = local.resource_group
  location = var.location
  tags     = var.tags
}

module "network" {
  source              = "./modules/network"
  name                = "${var.name_prefix}-${var.environment}"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = var.tags
}

module "registry" {
  source                     = "./modules/registry"
  name                       = local.registry_name
  location                   = var.location
  resource_group_name        = azurerm_resource_group.this.name
  private_endpoint_subnet_id = module.network.private_endpoint_subnet_id
  virtual_network_id         = module.network.virtual_network_id
  tags                       = var.tags
}

module "monitoring" {
  source              = "./modules/monitoring"
  name                = "${var.name_prefix}-${var.environment}-${local.suffix}"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = var.tags
}

module "key_vault" {
  source                     = "./modules/key-vault"
  name                       = local.vault_name
  location                   = var.location
  resource_group_name        = azurerm_resource_group.this.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  private_endpoint_subnet_id = module.network.private_endpoint_subnet_id
  virtual_network_id         = module.network.virtual_network_id
  deployment_public_ip       = var.deployment_public_ip
  tags                       = var.tags
}

module "aks" {
  source                          = "./modules/aks"
  name                            = local.cluster_name
  dns_prefix                      = "${var.name_prefix}-${var.environment}"
  location                        = var.location
  resource_group_name             = azurerm_resource_group.this.name
  subnet_id                       = module.network.aks_subnet_id
  acr_id                          = module.registry.id
  log_analytics_workspace_id      = module.monitoring.log_analytics_workspace_id
  kubernetes_version              = var.kubernetes_version
  node_vm_size                    = var.node_vm_size
  system_node_count               = var.system_node_count
  system_node_min_count           = var.system_node_min_count
  system_node_max_count           = var.system_node_max_count
  api_server_authorized_ip_ranges = var.deployment_public_ip != "" ? ["${var.deployment_public_ip}/32"] : []
  tags                            = var.tags
}

module "postgres" {
  source              = "./modules/postgres"
  name                = "pg-${var.name_prefix}-${var.environment}-${local.suffix}"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  subnet_id           = module.network.postgres_subnet_id
  virtual_network_id  = module.network.virtual_network_id
  key_vault_id        = module.key_vault.id
  administrator_login = local.postgres_admin_login
  postgresql_version  = var.postgresql_version
  tags                = var.tags

  depends_on = [module.key_vault]
}

resource "azurerm_user_assigned_identity" "shopping" {
  name                = "id-${var.name_prefix}-shopping-${local.suffix}"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = var.tags
}

resource "azurerm_role_assignment" "shopping_key_vault_secrets" {
  scope                = "${module.key_vault.id}/secrets/postgres-app-password"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.shopping.principal_id
}

resource "azurerm_federated_identity_credential" "shopping" {
  for_each                  = toset(local.app_subjects)
  name                      = "fic-${replace(each.value, ":", "-")}"
  user_assigned_identity_id = azurerm_user_assigned_identity.shopping.id
  issuer                    = module.aks.oidc_issuer_url
  subject                   = each.value
  audience                  = ["api://AzureADTokenExchange"]
}

resource "azurerm_role_assignment" "pipeline_cluster_user" {
  count                = var.pipeline_identity_object_id == "" ? 0 : 1
  scope                = module.aks.id
  role_definition_name = "Azure Kubernetes Service Cluster User Role"
  principal_id         = var.pipeline_identity_object_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "pipeline_aks_writer" {
  count                = var.pipeline_identity_object_id == "" ? 0 : 1
  scope                = module.aks.id
  role_definition_name = "Azure Kubernetes Service RBAC Writer"
  principal_id         = var.pipeline_identity_object_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "pipeline_acr_push" {
  count                = var.pipeline_identity_object_id == "" ? 0 : 1
  scope                = module.registry.id
  role_definition_name = "AcrPush"
  principal_id         = var.pipeline_identity_object_id
  principal_type       = "ServicePrincipal"
}
