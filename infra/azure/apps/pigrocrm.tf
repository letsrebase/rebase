# The CRM: one database per space, all on the shared server, opened by the app itself.

locals {
  pigrocrm = {
    production = {
      url         = "https://pigro.letsrebase.com"
      hub         = "https://letsrebase.com"
      connections = 25
    }
    preview = {
      url         = "https://preview.pigro.letsrebase.com"
      hub         = "https://preview.letsrebase.com"
      connections = 12
    }
  }

  pigrocrm_secrets = [
    "PIGROCRM_JWT_SECRET",
    "PIGROCRM_SLACK_CLIENT_SECRET",
    "PIGROCRM_SLACK_TOKEN_KEY",
  ]
  pigrocrm_api_secrets = [
    "PIGROCRM_DOCUMENSO_API_TOKEN",
    "PIGROCRM_DOCUMENSO_WEBHOOK_SECRET",
    "PIGROCRM_ENGAGEMENTS_TOKEN",
    "PIGROCRM_HUB_NOTICES_TOKEN",
    "PIGROCRM_MAILBOX_TOKEN_KEY",
    "PIGROCRM_REGISTRY_TOKEN",
    "PIGROCRM_RESEND_API_KEY",
    "PIGROCRM_VAPID_PRIVATE_KEY",
  ]
  # The preview has no Google application of its own.
  pigrocrm_google_secrets = ["PIGROCRM_GOOGLE_CLIENT_SECRET", "PIGROCRM_GOOGLE_TOKEN_KEY"]

  pigrocrm_env = concat(local.pigrocrm_secrets, [
    "PIGROCRM_ADMIN_DATABASE_URL", "PIGROCRM_DATABASE_NAMESPACE", "PIGROCRM_DATABASE_URL",
    "PIGROCRM_GOOGLE_SHARED_CLIENT", "PIGROCRM_MCP_FULL_ACCESS",
    "PIGROCRM_POSTHOG_HOST", "PIGROCRM_POSTHOG_KEY", "PIGROCRM_PUBLIC_URL", "PIGROCRM_ROOT_SLUG",
    "PIGROCRM_SLACK_CLIENT_ID", "PIGROCRM_STORAGE_BACKEND", "PIGROCRM_STORAGE_LOCAL_ROOT", "PIGROCRM_TIMEZONE",
  ])
  pigrocrm_api_env = concat(local.pigrocrm_api_secrets, [
    "PIGROCRM_DOCUMENSO_URL", "PIGROCRM_HUB_URL", "PIGROCRM_LEADS_SPACE", "PIGROCRM_MAIL_FROM",
  ])
}

variable "pigrocrm_public_ids" {
  description = "Public identifiers of the CRM, by environment. `google_client_id` null where there is no Google application."
  type = map(object({
    google_client_id = optional(string)
    slack_client_id  = string
    posthog_key      = string
    root_slug        = string
    leads_space      = string
    mcp_full_access  = bool
  }))
}

module "pigrocrm" {
  for_each = local.environments
  source   = "../modules/app"

  product      = "pigrocrm"
  environment  = each.key
  platform     = module.platform.platform
  registry_id  = data.azurerm_container_registry.this.id
  vault_admins = var.founders
  github       = { subject_prefix = local.repository, environment = "pigrocrm-${each.key}" }
}

# The owner role, which opens and deletes spaces.
module "pigrocrm_database" {
  for_each = local.environments
  source   = "../modules/database"

  app      = module.pigrocrm[each.key].app
  platform = module.platform.platform
  name     = each.key == "production" ? "pigrocrm" : "pigrocrm_preview"
  urls     = { admin-database-url = "postgresql+psycopg" }
}

# The role the requests run as. The app creates it at boot with the password in this URL,
# which is the only copy of it.
ephemeral "random_password" "pigrocrm_app" {
  for_each = local.environments
  length   = 40
  special  = false
}

resource "azurerm_key_vault_secret" "pigrocrm_app_url" {
  for_each         = local.environments
  name             = "database-url"
  key_vault_id     = module.pigrocrm[each.key].app.vault.id
  value_wo         = "postgresql+psycopg://${each.key == "production" ? "pigrocrm_app" : "pigrocrm_preview_app"}:${ephemeral.random_password.pigrocrm_app[each.key].result}@${module.platform.platform.postgres.fqdn}:5432/${each.key == "production" ? "pigrocrm" : "pigrocrm_preview"}?sslmode=require"
  value_wo_version = 1
  tags             = module.pigrocrm[each.key].app.tags
}

module "pigrocrm_site" {
  for_each = local.images.pigrocrm
  source   = "../modules/web-app"

  app                  = module.pigrocrm[each.key].app
  platform             = module.platform.platform
  health_path          = "/health"
  hostnames            = local.live.pigrocrm[each.key].hostnames
  managed_certificates = local.live.pigrocrm[each.key].managed ? local.live.pigrocrm[each.key].hostnames : []

  settings = merge(
    {
      # Both environments are on one server, and the app names its registry and its spaces by
      # itself (core/tenants/database.py). Until it reads this, the preview must not start.
      PIGROCRM_DATABASE_NAMESPACE   = each.key == "production" ? "" : "preview"
      PIGROCRM_DOCUMENSO_URL        = "https://firma.letsrebase.com"
      PIGROCRM_GOOGLE_SHARED_CLIENT = "true"
      PIGROCRM_HUB_URL              = local.pigrocrm[each.key].hub
      PIGROCRM_LEADS_SPACE          = var.pigrocrm_public_ids[each.key].leads_space
      PIGROCRM_MAIL_FROM            = "PigroCRM <ciao@letsrebase.com>"
      PIGROCRM_MCP_FULL_ACCESS      = tostring(var.pigrocrm_public_ids[each.key].mcp_full_access)
      PIGROCRM_POSTHOG_HOST         = "https://eu.i.posthog.com"
      PIGROCRM_POSTHOG_KEY          = var.pigrocrm_public_ids[each.key].posthog_key
      PIGROCRM_PUBLIC_URL           = local.pigrocrm[each.key].url
      PIGROCRM_ROOT_SLUG            = var.pigrocrm_public_ids[each.key].root_slug
      PIGROCRM_SLACK_CLIENT_ID      = var.pigrocrm_public_ids[each.key].slack_client_id
      PIGROCRM_STORAGE_BACKEND      = "local"
      # /home outlives a deploy, everything else in a container does not.
      PIGROCRM_STORAGE_LOCAL_ROOT = "/home/documents"
      PIGROCRM_TIMEZONE           = "Europe/Rome"
    },
    var.pigrocrm_public_ids[each.key].google_client_id == null ? {} : {
      PIGROCRM_GOOGLE_APP_UNVERIFIED = "true"
      PIGROCRM_GOOGLE_CLIENT_ID      = var.pigrocrm_public_ids[each.key].google_client_id
    },
    each.key != "production" ? {} : merge(local.backup, {
      BACKUP_ALL_DATABASES = "true"
      BACKUP_AT            = "03:00"
      BACKUP_BUCKET        = "rebase-pigrocrm-backup"
      BACKUP_HEAD_SQL      = "SELECT version_num FROM alembic_version"
      BACKUP_NAME          = "pigrocrm"
      PGDATABASE           = "pigrocrm"
      PGHOST               = module.platform.platform.postgres.fqdn
      PGUSER               = "pigrocrm"
    }),
  )

  secrets = merge(
    { PIGROCRM_DATABASE_URL = "database-url", PIGROCRM_ADMIN_DATABASE_URL = "admin-database-url" },
    { for name in concat(local.pigrocrm_secrets, local.pigrocrm_api_secrets) : name => lower(replace(name, "_", "-")) },
    var.pigrocrm_public_ids[each.key].google_client_id == null ? {} : {
      for name in local.pigrocrm_google_secrets : name => lower(replace(name, "_", "-"))
    },
    each.key != "production" ? {} : merge(
      { PGPASSWORD = "pigrocrm-role-password" },
      { for name in local.backup_secrets : name => lower(replace(name, "_", "-")) },
    ),
  )

  containers = merge(
    {
      edge = { image = each.value["edge"], port = 8080, main = true }
      api = {
        image = each.value["api"]
        port  = 8000
        env   = toset(concat(local.pigrocrm_env, local.pigrocrm_api_env, local.pigrocrm_google_env[each.key]))
      }
      mcp = {
        image   = each.value["api"]
        port    = 8001
        command = "uvicorn pigrocrm_mcp.http:app --host 0.0.0.0 --port 8001"
        env     = toset(concat(local.pigrocrm_env, local.pigrocrm_google_env[each.key]))
      }
      jobs = {
        image   = each.value["api"]
        port    = 8002
        command = "pigrocrm jobs"
        env     = toset(concat(local.pigrocrm_env, local.pigrocrm_api_env, local.pigrocrm_google_env[each.key]))
      }
    },
    each.key != "production" ? {} : {
      backup = {
        image   = each.value["backup"]
        command = local.backup_command
        port    = 8003
        env = toset(concat(keys(local.backup), local.backup_secrets, [
          "BACKUP_ALL_DATABASES", "BACKUP_AT", "BACKUP_BUCKET", "BACKUP_HEAD_SQL", "BACKUP_NAME",
          "PGDATABASE", "PGHOST", "PGPASSWORD", "PGUSER",
        ]))
      }
    },
  )

  depends_on = [module.pigrocrm_database, azurerm_key_vault_secret.pigrocrm_app_url]
}

locals {
  pigrocrm_google_env = {
    for environment, ids in var.pigrocrm_public_ids : environment =>
    ids.google_client_id == null ? [] : concat(local.pigrocrm_google_secrets, ["PIGROCRM_GOOGLE_APP_UNVERIFIED", "PIGROCRM_GOOGLE_CLIENT_ID"])
  }
}
