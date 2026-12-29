# The vault, and the function that starts and stops the machine.

data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "this" {
  name                       = var.vault_name
  location                   = local.location
  resource_group_name        = azurerm_resource_group.this.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  tags                       = local.tags
}

resource "azurerm_role_assignment" "vault_admins" {
  for_each             = var.vault_admins
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = each.value
}

# Read it from the vault and paste it into the App's settings.
ephemeral "random_password" "webhook" {
  length  = 48
  special = false
}

resource "azurerm_key_vault_secret" "webhook" {
  name             = "github-webhook-secret"
  key_vault_id     = azurerm_key_vault.this.id
  value_wo         = ephemeral.random_password.webhook.result
  value_wo_version = 1
  tags             = local.tags

  depends_on = [azurerm_role_assignment.vault_admins]
}

# A placeholder, so that the machine's role has a secret to point at. The real key is set by
# hand as a new version, which Terraform leaves alone while `value_wo_version` stays.
resource "azurerm_key_vault_secret" "app_key" {
  name             = "github-app-private-key"
  key_vault_id     = azurerm_key_vault.this.id
  value_wo         = "unset"
  value_wo_version = 1
  tags             = local.tags

  depends_on = [azurerm_role_assignment.vault_admins]
}

resource "azurerm_storage_account" "controller" {
  name                            = var.storage_account_name
  resource_group_name             = azurerm_resource_group.this.name
  location                        = local.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  tags                            = local.tags
}

resource "azurerm_storage_container" "this" {
  for_each           = toset(["deploy", "state"])
  name               = each.key
  storage_account_id = azurerm_storage_account.controller.id
}

resource "azurerm_service_plan" "controller" {
  name                = "${local.name}-controller"
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = local.tags
}

resource "azurerm_application_insights" "controller" {
  name                = "${local.name}-controller"
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  workspace_id        = module.platform.platform.log_workspace
  application_type    = "web"
  tags                = local.tags
}

resource "azurerm_function_app_flex_consumption" "controller" {
  name                = var.function_app_name
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  service_plan_id     = azurerm_service_plan.controller.id
  https_only          = true
  tags                = local.tags

  storage_container_type      = "blobContainer"
  storage_container_endpoint  = "${azurerm_storage_account.controller.primary_blob_endpoint}${azurerm_storage_container.this["deploy"].name}"
  storage_authentication_type = "SystemAssignedIdentity"

  runtime_name           = "python"
  runtime_version        = "3.13"
  instance_memory_in_mb  = 512
  maximum_instance_count = 40

  webdeploy_publish_basic_authentication_enabled = false

  identity {
    type = "SystemAssigned"
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.controller.connection_string
  }

  app_settings = {
    AzureWebJobsStorage__accountName = azurerm_storage_account.controller.name
    CI_POOL_LABEL                    = var.pool_label
    CI_VM_ID                         = azurerm_linux_virtual_machine.runner.id
    CI_STATE_URL                     = "${azurerm_storage_account.controller.primary_blob_endpoint}${azurerm_storage_container.this["state"].name}"
    CI_REPOSITORIES = jsonencode({
      for repo, names in local.covering : repo => distinct(concat(
        ["self-hosted", "linux", "x64", var.pool_label],
        flatten([for name in names : [for label in var.runners[name].labels : lower(label)]]),
      ))
    })
    GITHUB_APP_ID          = var.github_app_id
    GITHUB_APP_PRIVATE_KEY = "@Microsoft.KeyVault(VaultName=${azurerm_key_vault.this.name};SecretName=${azurerm_key_vault_secret.app_key.name})"
    GITHUB_WEBHOOK_SECRET  = "@Microsoft.KeyVault(VaultName=${azurerm_key_vault.this.name};SecretName=${azurerm_key_vault_secret.webhook.name})"
  }

  lifecycle {
    precondition {
      condition     = alltrue([for names in values(local.covering) : length(names) == 1])
      error_message = "Each allowed repository needs exactly one entry of runners: ${join(", ", [for repo, names in local.covering : repo if length(names) != 1])}."
    }
  }
}

# Its own runtime, deployment package and state.
resource "azurerm_role_assignment" "controller_storage" {
  scope                = azurerm_storage_account.controller.id
  role_definition_name = "Storage Blob Data Owner"
  principal_id         = azurerm_function_app_flex_consumption.controller.identity[0].principal_id
}

resource "azurerm_role_assignment" "controller_secrets" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_function_app_flex_consumption.controller.identity[0].principal_id
}

# Over Azure's resources, this is all it can do, and on this one machine.
resource "azurerm_role_definition" "vm_power" {
  name  = "${local.name} machine power"
  scope = azurerm_resource_group.this.id

  permissions {
    actions = [
      "Microsoft.Compute/virtualMachines/read",
      "Microsoft.Compute/virtualMachines/instanceView/read",
      "Microsoft.Compute/virtualMachines/start/action",
      "Microsoft.Compute/virtualMachines/deallocate/action",
    ]
  }

  assignable_scopes = [azurerm_resource_group.this.id]
}

resource "azurerm_role_assignment" "vm_power" {
  scope              = azurerm_linux_virtual_machine.runner.id
  role_definition_id = azurerm_role_definition.vm_power.role_definition_resource_id
  principal_id       = azurerm_function_app_flex_consumption.controller.identity[0].principal_id
}

output "vault_name" {
  description = "Where the App's private key goes and the webhook secret is read."
  value       = azurerm_key_vault.this.name
}

output "function_app_name" {
  description = "Where the controller's code is deployed."
  value       = azurerm_function_app_flex_consumption.controller.name
}
