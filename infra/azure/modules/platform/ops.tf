# The way into the network for a person: a container with psql on the shared plan, with no
# page to serve, reached through `az webapp ssh` and the caller's own Azure sign-in. It
# creates the role of a new database and restores dumps (infra/azure/ops/README.md).

resource "azurerm_user_assigned_identity" "ops" {
  name                = "${var.name}-ops"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

# The one secret of this vault it needs, not the vault.
resource "azurerm_role_assignment" "ops_admin_password" {
  scope                = azurerm_key_vault_secret.postgres_admin.resource_versionless_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.ops.principal_id
}

resource "azurerm_role_assignment" "ops_pull" {
  count                = local.ops_enabled ? 1 : 0
  scope                = var.registry_id
  role_definition_name = "Container Registry Repository Reader"
  principal_id         = azurerm_user_assigned_identity.ops.principal_id
  condition            = "((!(ActionMatches{'Microsoft.ContainerRegistry/registries/repositories/content/read'}) AND !(ActionMatches{'Microsoft.ContainerRegistry/registries/repositories/metadata/read'})) OR (@Request[Microsoft.ContainerRegistry/registries/repositories:name] StringEqualsIgnoreCase 'ops'))"
  condition_version    = "2.0"
}

resource "azurerm_linux_web_app" "ops" {
  count                     = local.ops_enabled ? 1 : 0
  name                      = "${var.name}-ops"
  location                  = var.location
  resource_group_name       = azurerm_resource_group.this.name
  service_plan_id           = azurerm_service_plan.this.id
  virtual_network_subnet_id = azurerm_subnet.apps.id
  https_only                = true
  tags                      = local.tags

  key_vault_reference_identity_id = azurerm_user_assigned_identity.ops.id

  ftp_publish_basic_authentication_enabled       = false
  webdeploy_publish_basic_authentication_enabled = false

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.ops.id]
  }

  site_config {
    always_on                                     = true
    ftps_state                                    = "Disabled"
    minimum_tls_version                           = "1.2"
    container_registry_use_managed_identity       = true
    container_registry_managed_identity_client_id = azurerm_user_assigned_identity.ops.client_id
    # Nobody reaches the container over HTTP; the shell goes through the SCM site.
    ip_restriction_default_action = "Deny"

    application_stack {
      docker_image_name   = trimprefix(var.ops_image, "${local.registry_host}/")
      docker_registry_url = "https://${local.registry_host}"
    }
  }

  app_settings = {
    WEBSITES_PORT     = "8080"
    AZURE_CLIENT_ID   = azurerm_user_assigned_identity.ops.client_id
    PGHOST            = azurerm_postgresql_flexible_server.this.fqdn
    PGUSER            = azurerm_postgresql_flexible_server.this.administrator_login
    PGSSLMODE         = "require"
    PGPASSWORD_SECRET = azurerm_key_vault_secret.postgres_admin.versionless_id
  }

  depends_on = [azurerm_role_assignment.ops_admin_password, azurerm_role_assignment.ops_pull]
}
