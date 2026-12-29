# A client's site that is only files, on the Free plan of Static Web Apps: 100 GB of traffic
# a month, two custom domains, HTTPS, a preview per pull request, no uptime promise. Ten
# apps per subscription. A site that needs a backend is a Web App, not this.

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
  description = "Site name, also its resource group."
  type        = string
}

variable "location" {
  description = "Where the control plane lives; the files are served from everywhere. Static Web Apps does not offer Sweden Central."
  type        = string
  default     = "westeurope"
}

variable "standard" {
  description = "Standard plan, for a site that passes the Free limits or needs an SLA."
  type        = bool
  default     = false
}

variable "subdomains" {
  description = "Names that already are a CNAME to `default_hostname`."
  type        = set(string)
  default     = []
}

variable "apex" {
  description = "Bare domain, validated with the TXT record of the output `apex_validation_token`."
  type        = string
  default     = null
}

variable "action_group_id" {
  description = "Who hears about the traffic."
  type        = string
}

variable "tags" {
  description = "Tags on every resource."
  type        = map(string)
  default     = {}
}

locals {
  tier = var.standard ? "Standard" : "Free"
}

resource "azurerm_resource_group" "this" {
  name     = "site-${var.name}"
  location = var.location
  tags     = var.tags
}

resource "azurerm_static_web_app" "this" {
  name                = var.name
  resource_group_name = azurerm_resource_group.this.name
  location            = var.location
  sku_tier            = local.tier
  sku_size            = local.tier
  tags                = var.tags

  lifecycle {
    # The deploy workflow writes these.
    ignore_changes = [repository_url, repository_branch]
  }
}

resource "azurerm_static_web_app_custom_domain" "subdomain" {
  for_each          = var.subdomains
  static_web_app_id = azurerm_static_web_app.this.id
  domain_name       = each.key
  validation_type   = "cname-delegation"
}

resource "azurerm_static_web_app_custom_domain" "apex" {
  count             = var.apex == null ? 0 : 1
  static_web_app_id = azurerm_static_web_app.this.id
  domain_name       = var.apex
  validation_type   = "dns-txt-token"
}

# 80 GB in 30 days, read as a day's share of it: the longest window of an alert is a day.
resource "azurerm_monitor_metric_alert" "traffic" {
  name                = "${var.name}-traffic"
  resource_group_name = azurerm_resource_group.this.name
  scopes              = [azurerm_static_web_app.this.id]
  description         = "${var.name} sends more than a day's share of 80 GB a month. The Free plan stops at 100 GB."
  severity            = 3
  frequency           = "PT1H"
  window_size         = "P1D"
  tags                = var.tags

  criteria {
    metric_namespace = "Microsoft.Web/staticSites"
    metric_name      = "BytesSent"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 80 * 1000 * 1000 * 1000 / 30
  }

  action {
    action_group_id = var.action_group_id
  }
}

output "default_hostname" {
  description = "Target of the CNAME."
  value       = azurerm_static_web_app.this.default_host_name
}

output "apex_validation_token" {
  description = "Value of the TXT record on the bare domain."
  value       = one(azurerm_static_web_app_custom_domain.apex[*].validation_token)
  sensitive   = true
}

output "deployment_token" {
  description = "Secret of the client repository's deploy workflow."
  value       = azurerm_static_web_app.this.api_key
  sensitive   = true
}
