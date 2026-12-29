resource "azurerm_monitor_action_group" "founders" {
  name                = "${var.name}-alerts"
  resource_group_name = azurerm_resource_group.this.name
  short_name          = substr(replace(var.name, "-", ""), 0, 12)
  tags                = local.tags

  dynamic "email_receiver" {
    for_each = var.alert_emails
    content {
      name                    = email_receiver.key
      email_address           = email_receiver.value
      use_common_alert_schema = true
    }
  }
}

locals {
  # One metric, one threshold each: the four ways this platform degrades before it stops.
  alerts = {
    plan-memory = {
      scope       = azurerm_service_plan.this.id
      namespace   = "Microsoft.Web/serverfarms"
      metric      = "MemoryPercentage"
      operator    = "GreaterThan"
      threshold   = 90
      description = "The plan is over 90% of its memory for 15 minutes: the next deploy may not fit. Raise plan_sku or move an app to a plan of its own."
    }
    postgres-cpu-credits = {
      scope       = azurerm_postgresql_flexible_server.this.id
      namespace   = "Microsoft.DBforPostgreSQL/flexibleServers"
      metric      = "cpu_credits_remaining"
      operator    = "LessThan"
      threshold   = 30
      description = "The database is running out of CPU credits and will slow down to its baseline. Raise postgres_sku."
    }
    postgres-connections = {
      scope       = azurerm_postgresql_flexible_server.this.id
      namespace   = "Microsoft.DBforPostgreSQL/flexibleServers"
      metric      = "active_connections"
      operator    = "GreaterThan"
      threshold   = floor((var.postgres_max_connections - 15) * 0.85)
      description = "The database is close to max_connections. Find the role in pg_stat_activity."
    }
    postgres-storage = {
      scope       = azurerm_postgresql_flexible_server.this.id
      namespace   = "Microsoft.DBforPostgreSQL/flexibleServers"
      metric      = "storage_percent"
      operator    = "GreaterThan"
      threshold   = 80
      description = "The database is over 80% of its storage. It grows by itself, and never shrinks."
    }
  }
}

resource "azurerm_monitor_metric_alert" "this" {
  for_each            = local.alerts
  name                = "${var.name}-${each.key}"
  resource_group_name = azurerm_resource_group.this.name
  scopes              = [each.value.scope]
  description         = each.value.description
  severity            = 2
  frequency           = "PT5M"
  window_size         = "PT15M"
  tags                = local.tags

  criteria {
    metric_namespace = each.value.namespace
    metric_name      = each.value.metric
    aggregation      = "Average"
    operator         = each.value.operator
    threshold        = each.value.threshold
  }

  action {
    action_group_id = azurerm_monitor_action_group.founders.id
  }
}
