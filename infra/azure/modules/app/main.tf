# The ground one environment of one product stands on: a resource group, a vault, the
# identity its containers run as, and the identity its GitHub Environment deploys with.
# Production and preview are two of these and share nothing but the platform, so a preview
# can read no production secret.

terraform {
  required_version = ">= 1.11"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
  }
}

variable "product" {
  description = "Product name, as in its repository path."
  type        = string
}

variable "environment" {
  description = "production or preview."
  type        = string

  validation {
    condition     = contains(["production", "preview"], var.environment)
    error_message = "An environment is production or preview."
  }
}

variable "platform" {
  description = "The `platform` output of modules/platform or modules/platform-lookup."
  type = object({
    name             = string
    location         = string
    plan_id          = string
    apps_subnet_id   = string
    log_workspace    = string
    action_group_id  = string
    postgres         = object({ id = string, fqdn = string })
    ops_principal_id = string
  })
}

variable "registry_id" {
  description = "Container registry the images come from."
  type        = string
}

variable "vault_admins" {
  description = "Object ids of the people who may read and write this vault, name to id."
  type        = map(string)
}

variable "github" {
  description = "Repository and GitHub Environment allowed to deploy, through OIDC. A branch or a fork cannot: the environment is part of the subject."
  type = object({
    repository  = string
    environment = string
  })
}

locals {
  # Azure stops a vault name at 24 characters, and it is global.
  short_environment = { production = "prod", preview = "prev" }[var.environment]
  vault_name        = "${var.platform.name}-${var.product}-${local.short_environment}"
  name              = "${var.platform.name}-${var.product}-${var.environment}"
  tags = {
    managed_by  = "terraform"
    platform    = var.platform.name
    product     = var.product
    environment = var.environment
  }
}

data "azurerm_client_config" "current" {}

resource "azurerm_resource_group" "this" {
  name     = local.name
  location = var.platform.location
  tags     = local.tags
}

resource "azurerm_key_vault" "this" {
  name                       = local.vault_name
  location                   = var.platform.location
  resource_group_name        = azurerm_resource_group.this.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = var.environment == "production"
  soft_delete_retention_days = var.environment == "production" ? 90 : 7
  tags                       = local.tags

  lifecycle {
    precondition {
      condition     = length(local.vault_name) <= 24
      error_message = "The vault name ${local.vault_name} is over 24 characters: shorten the product name."
    }
  }
}

resource "azurerm_role_assignment" "vault_admins" {
  for_each             = var.vault_admins
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = each.value
}

# --- what the containers run as ----------------------------------------------------------

resource "azurerm_user_assigned_identity" "runtime" {
  name                = "${local.name}-runtime"
  location            = var.platform.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

resource "azurerm_role_assignment" "runtime_secrets" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.runtime.principal_id
}

resource "azurerm_role_assignment" "runtime_pull" {
  scope                = var.registry_id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.runtime.principal_id
}

# --- what deploys them -------------------------------------------------------------------

resource "azurerm_user_assigned_identity" "deploy" {
  name                = "${local.name}-deploy"
  location            = var.platform.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "github" {
  name                      = "github"
  user_assigned_identity_id = azurerm_user_assigned_identity.deploy.id
  issuer                    = "https://token.actions.githubusercontent.com"
  audience                  = ["api://AzureADTokenExchange"]
  subject                   = "repo:${var.github.repository}:environment:${var.github.environment}"
}

resource "azurerm_role_assignment" "deploy_push" {
  scope                = var.registry_id
  role_definition_name = "AcrPush"
  principal_id         = azurerm_user_assigned_identity.deploy.principal_id
}

# This resource group only: it changes the web app and cannot read a secret.
resource "azurerm_role_assignment" "deploy_site" {
  scope                = azurerm_resource_group.this.id
  role_definition_name = "Website Contributor"
  principal_id         = azurerm_user_assigned_identity.deploy.principal_id
}

resource "azurerm_role_assignment" "deploy_identity" {
  scope                = azurerm_user_assigned_identity.runtime.id
  role_definition_name = "Managed Identity Operator"
  principal_id         = azurerm_user_assigned_identity.deploy.principal_id
}

output "app" {
  description = "What modules/web-app and modules/database need."
  value = {
    name              = local.name
    product           = var.product
    environment       = var.environment
    resource_group    = azurerm_resource_group.this.name
    resource_group_id = azurerm_resource_group.this.id
    vault = {
      id   = azurerm_key_vault.this.id
      name = azurerm_key_vault.this.name
    }
    runtime = {
      id           = azurerm_user_assigned_identity.runtime.id
      client_id    = azurerm_user_assigned_identity.runtime.client_id
      principal_id = azurerm_user_assigned_identity.runtime.principal_id
    }
    tags = local.tags
  }

  # A container that starts before its identity may read the vault fails its first start.
  depends_on = [azurerm_role_assignment.runtime_secrets, azurerm_role_assignment.runtime_pull, azurerm_role_assignment.vault_admins]
}

output "github_variables" {
  description = "Variables of the GitHub Environment. None is a secret."
  value = {
    AZURE_CLIENT_ID       = azurerm_user_assigned_identity.deploy.client_id
    AZURE_TENANT_ID       = data.azurerm_client_config.current.tenant_id
    AZURE_SUBSCRIPTION_ID = data.azurerm_client_config.current.subscription_id
    AZURE_RESOURCE_GROUP  = azurerm_resource_group.this.name
    AZURE_WEB_APP         = local.name
  }
}
