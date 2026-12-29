# Runs against invented Azure answers: no account, no network, a few seconds.

mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id       = "00000000-0000-0000-0000-000000000001"
      subscription_id = "00000000-0000-0000-0000-000000000000"
    }
  }
  mock_data "azurerm_service_plan" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.Web/serverFarms/rebase-plan", location = "swedencentral" }
  }
  mock_data "azurerm_subnet" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.Network/virtualNetworks/rebase-network/subnets/apps" }
  }
  mock_data "azurerm_log_analytics_workspace" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.OperationalInsights/workspaces/rebase-logs" }
  }
  mock_data "azurerm_monitor_action_group" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.Insights/actionGroups/rebase-alerts" }
  }
  mock_data "azurerm_postgresql_flexible_server" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.DBforPostgreSQL/flexibleServers/rebase-postgres", fqdn = "rebase-postgres.postgres.database.azure.com" }
  }
  mock_data "azurerm_user_assigned_identity" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.ManagedIdentity/userAssignedIdentities/rebase-ops", principal_id = "00000000-0000-0000-0000-000000000009" }
  }
  mock_resource "azurerm_resource_group" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci" }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.ManagedIdentity/userAssignedIdentities/rebase-ci-runner"
      principal_id = "00000000-0000-0000-0000-000000000002"
      client_id    = "00000000-0000-0000-0000-000000000003"
    }
  }
  mock_resource "azurerm_key_vault" {
    defaults = {
      id        = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.KeyVault/vaults/rebase-ci-vault"
      vault_uri = "https://rebase-ci-vault.vault.azure.net/"
    }
  }
  mock_resource "azurerm_key_vault_secret" {
    defaults = { resource_versionless_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.KeyVault/vaults/rebase-ci-vault/secrets/x" }
  }
  mock_resource "azurerm_virtual_network" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Network/virtualNetworks/rebase-ci-network" }
  }
  mock_resource "azurerm_subnet" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Network/virtualNetworks/rebase-ci-network/subnets/runner" }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Network/networkSecurityGroups/rebase-ci-runner" }
  }
  mock_resource "azurerm_public_ip" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Network/publicIPAddresses/rebase-ci-egress", ip_address = "192.0.2.1" }
  }
  mock_resource "azurerm_network_interface" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Network/networkInterfaces/rebase-ci-runner" }
  }
  mock_resource "azurerm_linux_virtual_machine" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Compute/virtualMachines/rebase-ci-runner" }
  }
  mock_resource "azurerm_storage_account" {
    defaults = {
      id                    = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Storage/storageAccounts/rebaseci"
      primary_blob_endpoint = "https://rebaseci.blob.core.windows.net/"
    }
  }
  mock_resource "azurerm_service_plan" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-ci/providers/Microsoft.Web/serverFarms/rebase-ci-controller" }
  }
  mock_resource "azurerm_function_app_flex_consumption" {
    defaults = {
      default_hostname = "rebase-ci-controller.azurewebsites.net"
      identity         = { principal_id = "00000000-0000-0000-0000-000000000004" }
    }
  }
  mock_resource "azurerm_role_definition" {
    defaults = { role_definition_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/roleDefinitions/00000000-0000-0000-0000-000000000005" }
  }
}

variables {
  subscription_id      = "00000000-0000-0000-0000-000000000000"
  storage_account_name = "rebaseci"
  github_app_id        = "123456"
  vault_admins         = { one = "00000000-0000-0000-0000-000000000006" }
  allowed_repositories = ["Acme/Widgets", "someone/tool"]
  runners = {
    acme    = { url = "https://github.com/acme", group = "private-clients" }
    someone = { url = "https://github.com/someone/tool", labels = ["Big"], slots = 1 }
  }
}

run "nothing_connects_to_the_machine" {
  assert {
    condition     = length(azurerm_network_security_group.runner.security_rule) == 0
    error_message = "The network security group must carry no rule of its own."
  }

  assert {
    condition     = azurerm_subnet_network_security_group_association.runner.network_security_group_id == azurerm_network_security_group.runner.id
    error_message = "The group must cover the runner's subnet."
  }
}

run "spot_machine" {
  assert {
    condition = (azurerm_linux_virtual_machine.runner.priority == "Spot" &&
      azurerm_linux_virtual_machine.runner.eviction_policy == "Deallocate" &&
    azurerm_linux_virtual_machine.runner.max_bid_price == -1)
    error_message = "The machine is Spot, deallocated on eviction, at any price up to pay-as-you-go."
  }
}

run "the_controller_only_drives_this_machine" {
  assert {
    condition     = azurerm_role_assignment.vm_power.scope == azurerm_linux_virtual_machine.runner.id
    error_message = "The role must be assigned on the machine alone."
  }

  assert {
    condition = toset(azurerm_role_definition.vm_power.permissions[0].actions) == toset([
      "Microsoft.Compute/virtualMachines/read",
      "Microsoft.Compute/virtualMachines/instanceView/read",
      "Microsoft.Compute/virtualMachines/start/action",
      "Microsoft.Compute/virtualMachines/deallocate/action",
    ])
    error_message = "The role reads, starts and deallocates, nothing else."
  }

  assert {
    condition     = azurerm_role_assignment.runner_app_key.scope == azurerm_key_vault_secret.app_key.resource_versionless_id
    error_message = "The machine reads the App's key only, not the vault."
  }
}

run "labels_and_registration_follow_the_owner" {
  assert {
    condition     = jsondecode(azurerm_function_app_flex_consumption.controller.app_settings["CI_REPOSITORIES"])["someone/tool"] == ["self-hosted", "linux", "x64", "rebase-ci", "big"]
    error_message = "A repository's labels are the pool's plus its owner's."
  }

  assert {
    condition = alltrue([
      for path, line in {
        "/etc/gha-runner/owners/acme.env"              = "API_PATH=\"orgs/acme\""
        "/etc/gha-runner/owners/someone.env"           = "API_PATH=\"repos/someone/tool\""
        "/etc/systemd/system/gha-runner-acme@.service" = "KillSignal=SIGKILL"
      } :
      strcontains(one([for f in yamldecode(nonsensitive(base64decode(azurerm_linux_virtual_machine.runner.custom_data))).write_files : f.content if f.path == path]), line)
    ])
    error_message = "cloud-init must carry each owner's registration target and unit."
  }
}

run "a_repository_without_runners_is_refused" {
  command = plan

  variables {
    allowed_repositories = ["elsewhere/repo"]
  }

  expect_failures = [azurerm_function_app_flex_consumption.controller]
}
