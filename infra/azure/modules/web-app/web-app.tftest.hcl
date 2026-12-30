# What the module must refuse, and what a container may see.

mock_provider "azurerm" {}
mock_provider "azapi" {}

variables {
  app = {
    name              = "rebase-x-production"
    environment       = "production"
    resource_group    = "rebase-x-production"
    resource_group_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-x-production"
    vault             = { id = "v", name = "rebase-x-prod" }
    runtime           = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/g/providers/Microsoft.ManagedIdentity/userAssignedIdentities/i", client_id = "c", principal_id = "p" }
    private_images    = false
    tags              = {}
  }
  platform = {
    location        = "swedencentral"
    plan_id         = "shared-plan"
    apps_subnet_id  = "subnet"
    log_workspace   = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/g/providers/Microsoft.OperationalInsights/workspaces/w"
    action_group_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/g/providers/Microsoft.Insights/actionGroups/a"
  }
  health_path = "/health"
  settings    = { PLAIN = "1" }
  secrets     = { TOKEN = "token" }
  containers = {
    web  = { image = "r/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", port = 8080, main = true, env = ["PLAIN"] }
    side = { image = "r/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", port = 9000, env_as = { API_TOKEN = "TOKEN" } }
  }
}

override_resource {
  target = azapi_resource.site
  values = {
    id     = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/g/providers/Microsoft.Web/sites/x"
    output = { properties = { defaultHostName = "x", inboundIpAddress = "192.0.2.1", customDomainVerificationId = "z" } }
  }
}

run "a_container_sees_only_what_it_asks_for" {
  command = plan

  assert {
    condition     = azapi_resource.container["web"].body.properties.environmentVariables == [{ name = "PLAIN", value = "PLAIN" }]
    error_message = "The web container asked for PLAIN only."
  }
  assert {
    condition     = azapi_resource.container["side"].body.properties.environmentVariables == [{ name = "API_TOKEN", value = "TOKEN" }]
    error_message = "env_as renames a setting for one container."
  }
  assert {
    condition     = alltrue([for c in azapi_resource.container : !c.body.properties.inheritAppSettingsAndConnectionStrings])
    error_message = "A container that inherits every setting reads its neighbours' secrets."
  }
  assert {
    condition     = contains(azapi_resource.site.body.properties.siteConfig.appSettings, { name = "TOKEN", value = "@Microsoft.KeyVault(VaultName=rebase-x-prod;SecretName=token)" })
    error_message = "A secret reaches the site as a vault reference."
  }
  assert {
    condition     = azapi_resource.site.body.properties.siteConfig.linuxFxVersion == "sitecontainers"
    error_message = "Without this the sidecars are ignored."
  }
}

run "public_images_need_no_account" {
  command = plan

  assert {
    condition     = alltrue([for c in azapi_resource.container : c.body.properties.authType == "Anonymous" && c.body.properties.userManagedIdentityClientId == null])
    error_message = "A public image is pulled by nobody in particular."
  }
}

run "private_images_use_the_apps_identity" {
  command = plan

  variables {
    app = {
      name              = "rebase-x-production"
      environment       = "production"
      resource_group    = "rebase-x-production"
      resource_group_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rebase-x-production"
      vault             = { id = "v", name = "rebase-x-prod" }
      runtime           = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/g/providers/Microsoft.ManagedIdentity/userAssignedIdentities/i", client_id = "c", principal_id = "p" }
      private_images    = true
      tags              = {}
    }
  }
  assert {
    condition     = alltrue([for c in azapi_resource.container : c.body.properties.authType == "UserAssigned" && c.body.properties.userManagedIdentityClientId == "c"])
    error_message = "Every container of a private app signs in to the registry as the app."
  }
}

run "two_containers_on_one_port" {
  command = plan
  variables {
    containers = {
      web  = { image = "r/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", port = 8080, main = true }
      side = { image = "r/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", port = 8080 }
    }
  }
  expect_failures = [var.containers]
}

run "a_tag_instead_of_a_digest" {
  command = plan
  variables {
    containers = { web = { image = "r/a:latest", port = 8080, main = true } }
  }
  expect_failures = [var.containers]
}

run "a_setting_nobody_declares" {
  command = plan
  variables {
    containers = {
      web = { image = "r/a@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", port = 8080, main = true, env = ["TYPO"] }
    }
  }
  expect_failures = [azapi_resource.site]
}
