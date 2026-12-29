# The one object modules/app, modules/web-app and modules/database take. platform-lookup
# rebuilds the same shape by name, for an app declared in another repository.
output "platform" {
  description = "Everything an app needs to know about the platform it runs on."
  value = {
    name            = var.name
    location        = var.location
    plan_id         = azurerm_service_plan.this.id
    apps_subnet_id  = azurerm_subnet.apps.id
    log_workspace   = azurerm_log_analytics_workspace.this.id
    action_group_id = azurerm_monitor_action_group.founders.id
    postgres = {
      id   = azurerm_postgresql_flexible_server.this.id
      fqdn = azurerm_postgresql_flexible_server.this.fqdn
    }
    ops_principal_id = azurerm_user_assigned_identity.ops.principal_id
  }
}

output "vault_name" {
  description = "Vault that holds the database administrator's password."
  value       = azurerm_key_vault.this.name
}
