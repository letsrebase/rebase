# rebase's own platform: what its products share, the container registry, and the budget.

terraform {
  required_version = ">= 1.11"

  backend "azurerm" {
    key = "platform.tfstate"
  }

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id
  resource_provider_registrations = "none"
  resource_providers_to_register = [
    "Microsoft.ContainerRegistry",
    "Microsoft.DBforPostgreSQL",
    "Microsoft.Insights",
    "Microsoft.KeyVault",
    "Microsoft.ManagedIdentity",
    "Microsoft.Network",
    "Microsoft.OperationalInsights",
    "Microsoft.Web",
  ]
}

variable "subscription_id" {
  description = "Subscription everything lives in. Not a secret."
  type        = string
}

variable "name" {
  description = "Platform name, the prefix of everything on it."
  type        = string
  default     = "rebase"
}

variable "registry_name" {
  description = "Container registry name: global, letters and digits only."
  type        = string
}

variable "founders" {
  description = "Object ids of the people who may read the platform's secrets, name to id."
  type        = map(string)
}

variable "alert_emails" {
  description = "Who receives the alerts, name to address."
  type        = map(string)
}

variable "monthly_budget" {
  description = "Expected spend of the whole subscription in a month, in its currency. The alerts are at 50%, 80% and 100% of it, and at 100% of the forecast."
  type        = number
  default     = 150
}

variable "budget_start" {
  description = "First day of the first month the budget counts, e.g. 2027-02-01T00:00:00Z."
  type        = string
}

variable "ops_image" {
  description = "Maintenance shell, by digest. Null on the first apply, before the registry holds it."
  type        = string
  default     = null
}

module "platform" {
  source = "../modules/platform"

  name        = var.name
  tags        = { product = "platform" }
  registry_id = azurerm_container_registry.this.id

  # Production and previews on one plan, Rividi's included. A plan loses about 1.1 GB to
  # Azure whatever its size, so one B3 (7 GB) holds more than two B2.
  plan_sku = "B3"

  # The limits of db_create add up to 75 here, 44 in the founder-owned products' roots and 60
  # in Rividi's, under the 185 that 15 reserved ones leave. The CRM's request role is made by the app and
  # has no limit of its own. 81 were open in all on 2026-12-23.
  postgres_sku             = "B_Standard_B1ms"
  postgres_max_connections = 200
  postgres_extensions      = ["btree_gin", "btree_gist", "pg_trgm", "unaccent", "vector"]

  alert_emails = var.alert_emails
  vault_admins = var.founders
  ops_image    = var.ops_image
}

resource "azurerm_resource_group" "registry" {
  name     = "${var.name}-registry"
  location = "swedencentral"
  tags     = { managed_by = "terraform", product = "platform" }
}

# One registry for public and private repositories: App Service pulls with its own identity,
# where GitHub's registry would need a person's token for every private image.
resource "azurerm_container_registry" "this" {
  name                = var.registry_name
  resource_group_name = azurerm_resource_group.registry.name
  location            = azurerm_resource_group.registry.location
  sku                 = "Basic"
  admin_enabled       = false
  # Permissions per repository, so that each environment reaches its own images only.
  role_assignment_mode = "AbacRepositoryPermissions"
  tags                 = { managed_by = "terraform", product = "platform" }
}

resource "azurerm_consumption_budget_subscription" "this" {
  name            = "monthly"
  subscription_id = "/subscriptions/${var.subscription_id}"
  amount          = var.monthly_budget
  time_grain      = "Monthly"

  time_period {
    start_date = var.budget_start
  }

  dynamic "notification" {
    for_each = { half = [50, "Actual"], most = [80, "Actual"], all = [100, "Actual"], forecast = [100, "Forecasted"] }
    content {
      enabled        = true
      operator       = "GreaterThanOrEqualTo"
      threshold      = notification.value[0]
      threshold_type = notification.value[1]
      contact_emails = values(var.alert_emails)
    }
  }
}

output "platform" {
  description = "Input of every app on this platform."
  value       = module.platform.platform
}

output "registry" {
  description = "Registry id and login server."
  value = {
    id           = azurerm_container_registry.this.id
    login_server = azurerm_container_registry.this.login_server
  }
}
