# The platform's own rules, planned against invented Azure answers.

mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = { tenant_id = "00000000-0000-0000-0000-000000000001" }
  }
}

variables {
  subscription_id = "00000000-0000-0000-0000-000000000000"
  registry_name   = "rebaseregistry"
  founders        = { one = "00000000-0000-0000-0000-000000000004" }
  alert_emails    = { one = "someone@example.com" }
  budget_start    = "2027-02-01T00:00:00Z"
}

run "first_apply_has_no_shell" {
  command = plan

  assert {
    condition     = module.platform.vault_name == "rebase-platform"
    error_message = "The vault takes the platform's name."
  }
  assert {
    condition     = azurerm_container_registry.this.admin_enabled == false
    error_message = "The registry must have no shared password."
  }
  assert {
    condition     = length(azurerm_consumption_budget_subscription.this.notification) == 4
    error_message = "Three thresholds on what was spent and one on the forecast."
  }
}
