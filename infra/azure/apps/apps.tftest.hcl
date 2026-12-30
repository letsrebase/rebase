# Plans against invented Azure answers: no account, no network, a few seconds.

mock_provider "azapi" {
  mock_resource "azapi_resource" {
    defaults = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.Web/sites/x"
      output = { properties = { defaultHostName = "x.azurewebsites.net", inboundIpAddress = "192.0.2.1", customDomainVerificationId = "ABC" } }
    }
  }
}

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
  mock_data "azurerm_container_registry" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.ContainerRegistry/registries/rebase" }
  }
  mock_resource "azurerm_resource_group" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/x" }
  }
  mock_resource "azurerm_key_vault" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.KeyVault/vaults/x" }
  }
  mock_resource "azurerm_key_vault_secret" {
    defaults = { resource_versionless_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.KeyVault/vaults/x/secrets/y", versionless_id = "https://x.vault.azure.net/secrets/y" }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.ManagedIdentity/userAssignedIdentities/x"
      principal_id = "00000000-0000-0000-0000-000000000002"
      client_id    = "00000000-0000-0000-0000-000000000003"
    }
  }
  mock_resource "azurerm_app_service_custom_hostname_binding" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.Web/sites/x/hostNameBindings/letsrebase.com" }
  }
  mock_resource "azurerm_app_service_managed_certificate" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-platform/providers/Microsoft.Web/certificates/letsrebase.com" }
  }
}

variables {
  subscription_id = "00000000-0000-0000-0000-000000000000"
  registry_name   = "rebase"
  founders        = { one = "00000000-0000-0000-0000-000000000004" }
  backup          = { r2_account_id = "account", cert_b64 = "Y2VydA==" }
  hub_public_ids = {
    production = { github_oauth_client_id = "a", google_oauth_client_id = "b", posthog_key = "c" }
    preview    = { github_oauth_client_id = "a", google_oauth_client_id = "b", posthog_key = "c" }
  }
  pigrocrm_public_ids = {
    production = { google_client_id = "a", slack_client_id = "b", posthog_key = "c", root_slug = "d", leads_space = "e", mcp_full_access = false }
    preview    = { slack_client_id = "b", posthog_key = "c", root_slug = "d", leads_space = "e", mcp_full_access = false }
  }
  vaultwarden_org_creators = ["someone@example.com"]
}

run "without_images_only_the_ground_exists" {
  assert {
    condition     = length(module.hub) == 2 && length(module.hub_site) == 0 && length(module.vaultwarden_site) == 0
    error_message = "An environment with no image must have its vault and identity and no Web App."
  }
}

run "every_app" {
  variables {
    images = {
      hub = {
        production = { edge = "r.azurecr.io/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", api = "r.azurecr.io/b@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", backup = "r.azurecr.io/c@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc" }
        preview    = { edge = "r.azurecr.io/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", api = "r.azurecr.io/b@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" }
      }
      pigrocrm = {
        production = { edge = "r.azurecr.io/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", api = "r.azurecr.io/b@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", backup = "r.azurecr.io/c@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc" }
        preview    = { edge = "r.azurecr.io/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", api = "r.azurecr.io/b@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" }
      }
      documenso   = { production = { documenso = "r.azurecr.io/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", backup = "r.azurecr.io/c@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc" } }
      vaultwarden = { production = { vaultwarden = "r.azurecr.io/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", backup = "r.azurecr.io/c@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc" } }
    }
    live = { hub = { production = { hostnames = ["letsrebase.com", "www.letsrebase.com"] } } }
  }

  assert {
    condition     = length(output.names) == 6
    error_message = "Six Web Apps: the hub and the CRM twice, Documenso and Vaultwarden once."
  }

  assert {
    condition     = strcontains(output.db_create["pigrocrm-production"], "--creates-databases") && !strcontains(output.db_create["hub-production"], "--creates-databases")
    error_message = "Only the CRM's role may open databases."
  }

  assert {
    condition     = output.github_variables["hub-preview"].AZURE_WEB_APP == "rebase-hub-preview" && output.github_variables["hub-preview"].AZURE_IMAGE_PREFIX != output.github_variables["hub-production"].AZURE_IMAGE_PREFIX
    error_message = "Each GitHub Environment names its own Web App and pushes images nobody else runs."
  }
}
