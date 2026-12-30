# rebase's own platform: what its products share, the registry of private images, and the budget.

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
  description = "Maintenance shell, by digest. Null until the image is pushed."
  type        = string
  default     = null
}

module "platform" {
  source = "../modules/platform"

  name = var.name
  tags = { product = "platform" }

  # Production and previews of every product but Rividi. Azure keeps about 1.1 GB of the plan
  # whatever its size: B2 leaves 2.4 GB, B3 5.9 GB, and changing one for the other is this line.
  plan_sku = "B3"

  # The limits of db_create add up to 75 here and 44 in the roots of Canonry, Embertold,
  # sazio and tata, under the 135 that 15 reserved connections leave. The CRM's request role
  # is made by the app and has no limit of its own.
  postgres_sku             = "B_Standard_B1ms"
  postgres_max_connections = 150
  postgres_extensions      = ["btree_gin", "btree_gist", "pg_trgm", "pgcrypto", "vector"]

  alert_emails = var.alert_emails
  vault_admins = var.founders
  ops_image    = var.ops_image
}

resource "azurerm_resource_group" "registry" {
  name     = "${var.name}-registry"
  location = "swedencentral"
  tags     = { managed_by = "terraform", product = "platform" }
}

# The images of private repositories, Rividi's included: App Service pulls them with the app's
# own identity, where GitHub's registry would need an account and a token that must never
# expire. Public repositories push to ghcr.io, and nothing of theirs is here.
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
