# The storage account that holds every other state file. Applied once, by a founder, before
# anything else exists; its own state moves into it right after (README, First apply).

terraform {
  required_version = ">= 1.11"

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
  storage_use_azuread             = true
  resource_provider_registrations = "none"
  resource_providers_to_register  = ["Microsoft.Storage"]
}

variable "subscription_id" {
  description = "Subscription everything lives in. Not a secret."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
  default     = "swedencentral"
}

variable "account_name" {
  description = "Storage account name: global, 3 to 24 lowercase letters and digits."
  type        = string
}

variable "operators" {
  description = "Object ids of the people who run Terraform, name to id."
  type        = map(string)
}

resource "azurerm_resource_group" "state" {
  name     = "terraform-state"
  location = var.location
  tags     = { managed_by = "terraform" }
}

resource "azurerm_storage_account" "state" {
  name                            = var.account_name
  resource_group_name             = azurerm_resource_group.state.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "ZRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  # Reading a state is a sign-in, never a key somebody copied.
  shared_access_key_enabled = false
  tags                      = { managed_by = "terraform" }

  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 90
    }
    container_delete_retention_policy {
      days = 90
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_role_assignment" "operators" {
  for_each             = var.operators
  scope                = azurerm_storage_account.state.id
  role_definition_name = "Storage Blob Data Owner"
  principal_id         = each.value
}

resource "azurerm_storage_container" "state" {
  name               = "state"
  storage_account_id = azurerm_storage_account.state.id

  depends_on = [azurerm_role_assignment.operators]
}

output "backend" {
  description = "Content of backend.hcl, next to each root. The key of each state is in its own code."
  value       = <<-TEXT
    subscription_id      = "${var.subscription_id}"
    resource_group_name  = "${azurerm_resource_group.state.name}"
    storage_account_name = "${azurerm_storage_account.state.name}"
    container_name       = "${azurerm_storage_container.state.name}"
    use_azuread_auth     = true
  TEXT
}
