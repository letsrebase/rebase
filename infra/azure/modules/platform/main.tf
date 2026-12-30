# What the apps of one platform share: a private network, one App Service plan, one
# PostgreSQL server, a log workspace, alerts, and a shell inside the network. An app is
# modules/app plus modules/web-app, and lives in a resource group of its own.

locals {
  tags          = merge({ managed_by = "terraform", platform = var.name }, var.tags)
  apps_subnet   = cidrsubnet(var.address_space, 4, 0)
  pg_subnet     = cidrsubnet(var.address_space, 6, 4)
  zone_suffix   = "postgres.database.azure.com"
  ops_enabled   = var.ops_image != null
  registry_host = local.ops_enabled ? split("/", var.ops_image)[0] : null
}

data "azurerm_client_config" "current" {}

resource "azurerm_resource_group" "this" {
  name     = "${var.name}-platform"
  location = var.location
  tags     = local.tags
}

# --- network -----------------------------------------------------------------------------

resource "azurerm_virtual_network" "this" {
  name                = "${var.name}-network"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  address_space       = [var.address_space]
  tags                = local.tags
}

# A /26: each instance of the plan takes an address, twice as many while it is resized, and
# a second plan can only join a subnet of this size or larger.
resource "azurerm_subnet" "apps" {
  name                 = "apps"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [local.apps_subnet]

  delegation {
    name = "app-service"
    service_delegation {
      name    = "Microsoft.Web/serverFarms"
      actions = ["Microsoft.Network/virtualNetworks/subnets/action"]
    }
  }
}

resource "azurerm_subnet" "postgres" {
  name                 = "postgres"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [local.pg_subnet]

  delegation {
    name = "postgres"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_private_dns_zone" "postgres" {
  name                = "${var.name}.private.${local.zone_suffix}"
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "postgres" {
  name                = "${var.name}-network"
  private_dns_zone_id = azurerm_private_dns_zone.postgres.id
  virtual_network_id  = azurerm_virtual_network.this.id
  tags                = local.tags
}

# --- compute -----------------------------------------------------------------------------

resource "azurerm_service_plan" "this" {
  name                = "${var.name}-plan"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  os_type             = "Linux"
  sku_name            = var.plan_sku
  worker_count        = var.plan_workers
  tags                = local.tags
}

# --- logs --------------------------------------------------------------------------------

resource "azurerm_log_analytics_workspace" "this" {
  name                = "${var.name}-logs"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = var.log_daily_cap_gb
  tags                = local.tags
}

# --- secrets of the platform itself ------------------------------------------------------

resource "azurerm_key_vault" "this" {
  name                       = "${var.name}-platform"
  location                   = var.location
  resource_group_name        = azurerm_resource_group.this.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = true
  soft_delete_retention_days = 90
  tags                       = local.tags
}

resource "azurerm_role_assignment" "vault_admins" {
  for_each             = var.vault_admins
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = each.value
}

# --- database ----------------------------------------------------------------------------

# The password is generated here, handed to the server and then to the vault as write-only
# arguments, and never stored in the plan or the state. Raising the version rotates both.
ephemeral "random_password" "postgres_admin" {
  length  = 40
  special = false
}

locals {
  postgres_password_version = 1
}

resource "azurerm_postgresql_flexible_server" "this" {
  name                              = "${var.name}-postgres"
  location                          = var.location
  resource_group_name               = azurerm_resource_group.this.name
  version                           = "18"
  sku_name                          = var.postgres_sku
  storage_mb                        = var.postgres_storage_mb
  auto_grow_enabled                 = true
  backup_retention_days             = var.postgres_backup_days
  delegated_subnet_id               = azurerm_subnet.postgres.id
  private_dns_zone_id               = azurerm_private_dns_zone.postgres.id
  public_network_access_enabled     = false
  administrator_login               = "platform_admin"
  administrator_password_wo         = ephemeral.random_password.postgres_admin.result
  administrator_password_wo_version = local.postgres_password_version
  tags                              = local.tags

  maintenance_window {
    day_of_week  = 0
    start_hour   = 2
    start_minute = 0
  }

  lifecycle {
    prevent_destroy = true
    # Azure picks the zone when none is asked for.
    ignore_changes = [zone]
  }

  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgres]
}

# After the server, never beside it: a server that fails leaves no password behind, and the
# minutes it takes are enough for the vault's permissions to spread.
resource "azurerm_key_vault_secret" "postgres_admin" {
  name             = "postgres-admin-password"
  key_vault_id     = azurerm_key_vault.this.id
  value_wo         = ephemeral.random_password.postgres_admin.result
  value_wo_version = local.postgres_password_version
  tags             = local.tags

  depends_on = [azurerm_postgresql_flexible_server.this, azurerm_role_assignment.vault_admins]
}

resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  name      = "azure.extensions"
  server_id = azurerm_postgresql_flexible_server.this.id
  value     = join(",", sort([for e in var.postgres_extensions : upper(e)]))
}

resource "azurerm_postgresql_flexible_server_configuration" "max_connections" {
  name      = "max_connections"
  server_id = azurerm_postgresql_flexible_server.this.id
  value     = tostring(var.postgres_max_connections)
}
