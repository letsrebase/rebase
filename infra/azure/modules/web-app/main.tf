# One environment of one product as a Web App: a main container that receives the traffic
# and up to nine sidecars. They share one network namespace, so they talk over localhost
# and no two may listen on the same port.
#
# The site is declared with azapi: azurerm has no resource for sidecars, and its Linux web
# app would fight over `linuxFxVersion`, which must read `sitecontainers`.

terraform {
  required_version = ">= 1.11"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
    azapi = {
      source  = "azure/azapi"
      version = "~> 2.14"
    }
  }
}

variable "app" {
  description = "The `app` output of modules/app."
  type = object({
    name              = string
    environment       = string
    resource_group    = string
    resource_group_id = string
    vault             = object({ id = string, name = string })
    runtime           = object({ id = string, client_id = string, principal_id = string })
    tags              = map(string)
  })
}

variable "platform" {
  description = "The `platform` output of modules/platform or modules/platform-lookup."
  type = object({
    location        = string
    plan_id         = string
    apps_subnet_id  = string
    log_workspace   = string
    action_group_id = string
  })
}

variable "settings" {
  description = "Plain values, by setting name."
  type        = map(string)
  default     = {}
}

variable "secrets" {
  description = "Setting name to the name of a secret in the app's vault. List only secrets that exist: Azure hands the container the literal reference when one is missing."
  type        = map(string)
  default     = {}
}

variable "registry_username" {
  description = "GitHub account that pulls private images from ghcr.io. Null for public ones. It must read these packages and nothing else: GitHub's registry accepts only a classic token, which opens everything its account can read."
  type        = string
  default     = null
}

variable "registry_token" {
  description = "Classic token of `registry_username`, scope read:packages. Never written to the state or a plan, so every apply needs it."
  type        = string
  default     = null
  ephemeral   = true
  sensitive   = true

  validation {
    condition     = (var.registry_username == null) == (var.registry_token == null)
    error_message = "Private images need both registry_username and registry_token (TF_VAR_registry_token), public ones neither."
  }
}

variable "containers" {
  description = <<-TEXT
    Container name to its definition. `env` lists the settings the container sees, each one
    under its own name; `env_as` maps a variable to a setting with another name. Nothing
    else is visible to it. `command` is a plain command line, not a shell script. `mounts`
    maps a path to a scratch directory shared between the containers, lost at a restart:
    what must stay goes under /home.
  TEXT
  type = map(object({
    image   = string
    port    = number
    main    = optional(bool, false)
    command = optional(string)
    env     = optional(set(string), [])
    env_as  = optional(map(string), {})
    mounts  = optional(map(string), {})
  }))

  validation {
    condition     = length([for c in var.containers : c if c.main]) == 1
    error_message = "Exactly one container is the main one."
  }

  validation {
    condition     = length(var.containers) <= 10
    error_message = "A Web App runs one main container and nine sidecars at most."
  }

  validation {
    condition     = length(distinct([for c in var.containers : c.port])) == length(var.containers)
    error_message = "Containers of one app share localhost: every port must differ. Give a container that does not listen a port of its own all the same."
  }

  validation {
    condition     = alltrue([for c in var.containers : contains([80, 8080], c.port) if c.main])
    error_message = "App Service sends traffic to port 80 or 8080 of the main container only."
  }

  validation {
    condition     = alltrue([for c in var.containers : can(regex("@sha256:[0-9a-f]{64}$", c.image))])
    error_message = "Pin every image by digest."
  }
}

variable "health_path" {
  description = "Path that answers 200 only when the app can serve, database included."
  type        = string
}

variable "always_on" {
  description = "Keep the app loaded with no traffic. Off, its in-process timers stop too."
  type        = bool
  default     = true
}

variable "hostnames" {
  description = "Names the app answers on. Each needs its `asuid` TXT record first (output `domain_verification_id`)."
  type        = set(string)
  default     = []
}

variable "managed_certificates" {
  description = "Names whose DNS already points here, so that Azure can issue their free certificate. Before that, upload the certificate in use (README, Moving a name)."
  type        = set(string)
  default     = []
}

variable "enabled" {
  description = "False stops the app and keeps everything it owns."
  type        = bool
  default     = true
}

locals {
  settings = merge(
    var.settings,
    { for name, secret in var.secrets : name => "@Microsoft.KeyVault(VaultName=${var.app.vault.name};SecretName=${secret})" },
    # /home is a network share that outlives a deploy. Nothing else in a container does.
    { WEBSITES_ENABLE_APP_SERVICE_STORAGE = "true" },
  )

  environment = {
    for name, c in var.containers : name => merge({ for s in c.env : s => s }, c.env_as)
  }

  unknown_settings = distinct(flatten([
    for name, env in local.environment : [for setting in values(env) : setting if !contains(keys(local.settings), setting)]
  ]))
}

resource "azapi_resource" "site" {
  type      = "Microsoft.Web/sites@2025-03-01"
  name      = var.app.name
  parent_id = var.app.resource_group_id
  location  = var.platform.location
  tags      = var.app.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [var.app.runtime.id]
  }

  body = {
    kind = "app,linux,container"
    properties = {
      enabled                   = var.enabled
      serverFarmId              = var.platform.plan_id
      virtualNetworkSubnetId    = var.platform.apps_subnet_id
      httpsOnly                 = true
      clientAffinityEnabled     = false
      keyVaultReferenceIdentity = var.app.runtime.id
      siteConfig = {
        linuxFxVersion                      = "sitecontainers"
        alwaysOn                            = var.always_on
        healthCheckPath                     = var.health_path
        ftpsState                           = "Disabled"
        minTlsVersion                       = "1.2"
        http20Enabled                       = true
        appSettings                         = [for name in sort(keys(local.settings)) : { name = name, value = local.settings[name] }]
        ipSecurityRestrictionsDefaultAction = "Allow"
      }
    }
  }

  response_export_values = ["properties.customDomainVerificationId", "properties.defaultHostName", "properties.inboundIpAddress"]

  lifecycle {
    precondition {
      condition     = length(local.unknown_settings) == 0
      error_message = "A container asks for settings nobody declares: ${join(", ", local.unknown_settings)}."
    }
  }
}

# The deploy changes the image, not Terraform: `image` is what the app is first created with.
resource "azapi_resource" "container" {
  for_each  = var.containers
  type      = "Microsoft.Web/sites/sitecontainers@2025-03-01"
  name      = each.key
  parent_id = azapi_resource.site.id

  body = {
    properties = {
      image                                  = each.value.image
      isMain                                 = each.value.main
      targetPort                             = tostring(each.value.port)
      startUpCommand                         = each.value.command
      authType                               = var.registry_username == null ? "Anonymous" : "UserCredentials"
      userName                               = var.registry_username
      inheritAppSettingsAndConnectionStrings = false
      # `value` is the name of a setting, not a value: Azure resolves it at start.
      environmentVariables = [for name in sort(keys(local.environment[each.key])) : { name = name, value = local.environment[each.key][name] }]
      volumeMounts         = [for path in sort(keys(each.value.mounts)) : { containerMountPath = path, volumeSubPath = each.value.mounts[path] }]
    }
  }

  sensitive_body = var.registry_username == null ? null : { properties = { passwordSecret = var.registry_token } }

  ignore_null_property = true
  ignore_body_changes  = ["properties.image"]
}

# No password publishing: a deploy signs in to Azure or does not happen.
resource "azapi_update_resource" "no_basic_auth" {
  for_each  = toset(["ftp", "scm"])
  type      = "Microsoft.Web/sites/basicPublishingCredentialsPolicies@2025-03-01"
  name      = each.key
  parent_id = azapi_resource.site.id
  body      = { properties = { allow = false } }
}

resource "azurerm_monitor_diagnostic_setting" "logs" {
  name                       = "logs"
  target_resource_id         = azapi_resource.site.id
  log_analytics_workspace_id = var.platform.log_workspace

  enabled_log {
    category = "AppServiceConsoleLogs"
  }

  enabled_log {
    category = "AppServicePlatformLogs"
  }
}

# --- names and certificates --------------------------------------------------------------

resource "azurerm_app_service_custom_hostname_binding" "this" {
  for_each            = var.hostnames
  hostname            = each.key
  app_service_name    = azapi_resource.site.name
  resource_group_name = var.app.resource_group

  lifecycle {
    # Set by the certificate binding below, or by the certificate uploaded for a move.
    ignore_changes = [ssl_state, thumbprint]
  }
}

resource "azurerm_app_service_managed_certificate" "this" {
  for_each                   = var.managed_certificates
  custom_hostname_binding_id = azurerm_app_service_custom_hostname_binding.this[each.key].id
  tags                       = var.app.tags
}

resource "azurerm_app_service_certificate_binding" "this" {
  for_each            = var.managed_certificates
  hostname_binding_id = azurerm_app_service_custom_hostname_binding.this[each.key].id
  certificate_id      = azurerm_app_service_managed_certificate.this[each.key].id
  ssl_state           = "SniEnabled"
}

# --- is it up ----------------------------------------------------------------------------

resource "azurerm_monitor_metric_alert" "health" {
  count               = var.app.environment == "production" ? 1 : 0
  name                = "${var.app.name}-health"
  resource_group_name = var.app.resource_group
  scopes              = [azapi_resource.site.id]
  description         = "${var.app.name} fails its own health check on ${var.health_path}."
  severity            = 1
  frequency           = "PT1M"
  window_size         = "PT5M"
  tags                = var.app.tags

  criteria {
    metric_namespace = "Microsoft.Web/sites"
    metric_name      = "HealthCheckStatus"
    aggregation      = "Average"
    operator         = "LessThan"
    threshold        = 100
  }

  action {
    action_group_id = var.platform.action_group_id
  }
}

output "site_id" {
  description = "Resource id of the Web App."
  value       = azapi_resource.site.id
}

output "default_hostname" {
  description = "Target of a CNAME."
  value       = azapi_resource.site.output.properties.defaultHostName
}

output "inbound_ip" {
  description = "Target of the A record of a bare domain, which cannot be a CNAME."
  value       = azapi_resource.site.output.properties.inboundIpAddress
}

output "domain_verification_id" {
  description = "Value of the `asuid.<name>` TXT record."
  value       = azapi_resource.site.output.properties.customDomainVerificationId
}
