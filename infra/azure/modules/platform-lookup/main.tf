# The `platform` object of modules/platform, rebuilt from the names it gives its resources.
# For an app whose Terraform lives in another repository: it reads no state file, so it
# needs no access to one, and an app can only refer to a platform that exists.

terraform {
  required_version = ">= 1.11"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
  }
}

variable "name" {
  description = "Name of the platform, the one its own Terraform was given."
  type        = string
}

locals {
  resource_group = "${var.name}-platform"
}

data "azurerm_service_plan" "this" {
  name                = "${var.name}-plan"
  resource_group_name = local.resource_group
}

data "azurerm_subnet" "apps" {
  name                 = "apps"
  virtual_network_name = "${var.name}-network"
  resource_group_name  = local.resource_group
}

data "azurerm_log_analytics_workspace" "this" {
  name                = "${var.name}-logs"
  resource_group_name = local.resource_group
}

data "azurerm_monitor_action_group" "founders" {
  name                = "${var.name}-alerts"
  resource_group_name = local.resource_group
}

data "azurerm_postgresql_flexible_server" "this" {
  name                = "${var.name}-postgres"
  resource_group_name = local.resource_group
}

data "azurerm_user_assigned_identity" "ops" {
  name                = "${var.name}-ops"
  resource_group_name = local.resource_group
}

output "platform" {
  description = "Same object as the output of modules/platform."
  value = {
    name            = var.name
    location        = data.azurerm_service_plan.this.location
    plan_id         = data.azurerm_service_plan.this.id
    apps_subnet_id  = data.azurerm_subnet.apps.id
    log_workspace   = data.azurerm_log_analytics_workspace.this.id
    action_group_id = data.azurerm_monitor_action_group.founders.id
    postgres = {
      id   = data.azurerm_postgresql_flexible_server.this.id
      fqdn = data.azurerm_postgresql_flexible_server.this.fqdn
    }
    ops_principal_id = data.azurerm_user_assigned_identity.ops.principal_id
  }
}
