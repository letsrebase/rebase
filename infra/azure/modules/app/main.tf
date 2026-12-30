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
  description = "Azure registry that holds this product's private images. Null when they are public, on ghcr.io."
  type        = string
  default     = null
}

variable "vault_admins" {
  description = "Object ids of the people who may read and write this vault, name to id."
  type        = map(string)
}

variable "github" {
  description = <<-TEXT
    Who may deploy, through GitHub's OIDC. `subject_prefix` is what GitHub calls the
    repository in its tokens, numeric ids included on newer ones: `gh api
    repos/<owner>/<name>/actions/oidc/customization/sub --jq .sub_claim_prefix`. Any branch
    can name an environment, so the environment itself must be restricted to the refs that
    release it (README, First apply).
  TEXT
  type = object({
    subject_prefix = string
    environment    = string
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

# Private images only. The identity reaches `<platform>-<product>-<environment>/` and nothing
# else: a preview can neither read nor replace what production runs, nor another product's.
locals {
  repository_prefix = "${local.name}/"
  repository_read   = ["content/read", "metadata/read"]
  # Every action of the deploy's role: one left out here would be allowed on any repository.
  repository_write = ["content/read", "content/write", "content/delete", "metadata/read", "metadata/write", "metadata/delete"]
  own_repositories = {
    for access, actions in { read = local.repository_read, write = local.repository_write } : access => join(" ", [
      "((${join(" AND ", [for a in actions : "!(ActionMatches{'Microsoft.ContainerRegistry/registries/repositories/${a}'})"])})",
      "OR (@Request[Microsoft.ContainerRegistry/registries/repositories:name] StringStartsWithIgnoreCase '${local.repository_prefix}'))",
    ])
  }
}

resource "azurerm_role_assignment" "runtime_pull" {
  count                = var.registry_id == null ? 0 : 1
  scope                = var.registry_id
  role_definition_name = "Container Registry Repository Reader"
  principal_id         = azurerm_user_assigned_identity.runtime.principal_id
  condition            = local.own_repositories.read
  condition_version    = "2.0"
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
  subject                   = "${var.github.subject_prefix}:environment:${var.github.environment}"
}

resource "azurerm_role_assignment" "deploy_push" {
  count                = var.registry_id == null ? 0 : 1
  scope                = var.registry_id
  role_definition_name = "Container Registry Repository Contributor"
  principal_id         = azurerm_user_assigned_identity.deploy.principal_id
  condition            = local.own_repositories.write
  condition_version    = "2.0"
}

# This resource group only. Whoever can change what the app runs can make it print its own
# secrets, so a deploy to an environment is access to that environment's secrets.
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
    private_images = var.registry_id != null
    tags           = local.tags
  }

  # A container that starts before its identity may read the vault fails its first start.
  depends_on = [azurerm_role_assignment.runtime_secrets, azurerm_role_assignment.runtime_pull, azurerm_role_assignment.vault_admins]
}

output "github_variables" {
  description = "Variables of the GitHub Environment. None is a secret."
  value = merge({
    AZURE_CLIENT_ID       = azurerm_user_assigned_identity.deploy.client_id
    AZURE_TENANT_ID       = data.azurerm_client_config.current.tenant_id
    AZURE_SUBSCRIPTION_ID = data.azurerm_client_config.current.subscription_id
    AZURE_RESOURCE_GROUP  = azurerm_resource_group.this.name
    AZURE_WEB_APP         = local.name
  }, var.registry_id == null ? {} : { AZURE_IMAGE_PREFIX = local.repository_prefix })
}
