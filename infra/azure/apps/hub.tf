# letsrebase.com: the website, the hub, its API and its MCP server behind one nginx, since
# they share one name.

locals {
  hub = {
    production = {
      url         = "https://letsrebase.com"
      crm         = "https://pigro.letsrebase.com"
      connections = 15
    }
    preview = {
      url         = "https://preview.letsrebase.com"
      crm         = "https://preview.pigro.letsrebase.com"
      connections = 8
    }
  }

  hub_secrets = [
    "REBASE_GITHUB_OAUTH_CLIENT_SECRET",
    "REBASE_GITHUB_TOKEN",
    "REBASE_GOOGLE_OAUTH_CLIENT_SECRET",
    "REBASE_PIGRO_ENGAGEMENTS_TOKEN",
    "REBASE_PIGRO_NOTICES_TOKEN",
    "REBASE_PIGRO_REGISTRY_TOKEN",
    "REBASE_RESEND_API_KEY",
    "REBASE_SECRETS_KEY",
  ]
  hub_production_secrets = concat(["REBASE_RESEND_WEBHOOK_SECRET"], local.backup_secrets)

  # The API, its MCP server and the jobs are one image and read one configuration.
  hub_env = [
    "REBASE_CAMPAIGN_DAILY_RESERVE", "REBASE_CAMPAIGN_FROM", "REBASE_CAMPAIGN_GAP_DAYS",
    "REBASE_CARDS_LOOP", "REBASE_CONTRACTS_MAIL", "REBASE_DATABASE_URL", "REBASE_GITHUB_TOKEN",
    "REBASE_HUB_URL", "REBASE_MAIL_FROM", "REBASE_PIGRO_API_URL", "REBASE_PIGRO_ENGAGEMENTS_TOKEN",
    "REBASE_PIGRO_REGISTRY_TOKEN", "REBASE_RESEND_API_KEY", "REBASE_SECRETS_KEY",
  ]
  hub_api_env = [
    "REBASE_GITHUB_OAUTH_CLIENT_ID", "REBASE_GITHUB_OAUTH_CLIENT_SECRET", "REBASE_GOOGLE_OAUTH_CLIENT_ID",
    "REBASE_GOOGLE_OAUTH_CLIENT_SECRET", "REBASE_PIGRO_NOTICES_TOKEN", "REBASE_POSTHOG_HOST",
    "REBASE_POSTHOG_KEY", "REBASE_SIGNUP_URL",
  ]
}

variable "hub_public_ids" {
  description = "Public identifiers of the hub, by environment: OAuth client ids and the PostHog project key."
  type = map(object({
    github_oauth_client_id = string
    google_oauth_client_id = string
    posthog_key            = string
    openai_pixel_id        = optional(string)
  }))
}

module "hub" {
  for_each = local.environments
  source   = "../modules/app"

  product      = "hub"
  environment  = each.key
  platform     = module.platform.platform
  registry_id  = data.azurerm_container_registry.this.id
  vault_admins = var.founders
  github       = { subject_prefix = local.repository, environment = "hub-${each.key}" }
}

module "hub_database" {
  for_each = local.environments
  source   = "../modules/database"

  app      = module.hub[each.key].app
  platform = module.platform.platform
  name     = each.key == "production" ? "hub" : "hub_preview"
  urls     = { database-url = "postgresql+psycopg" }
}

module "hub_site" {
  for_each = local.images.hub
  source   = "../modules/web-app"

  app                  = module.hub[each.key].app
  platform             = module.platform.platform
  health_path          = "/health"
  hostnames            = local.live.hub[each.key].hostnames
  managed_certificates = local.live.hub[each.key].managed ? local.live.hub[each.key].hostnames : []

  settings = merge(
    {
      REBASE_CAMPAIGN_DAILY_RESERVE = "25"
      REBASE_CAMPAIGN_FROM          = "Ivan di rebase <ciao@letsrebase.com>"
      REBASE_CAMPAIGN_GAP_DAYS      = "3"
      REBASE_CARDS_LOOP             = "off"
      REBASE_CONTRACTS_MAIL         = "ciao@letsrebase.com"
      REBASE_GITHUB_OAUTH_CLIENT_ID = var.hub_public_ids[each.key].github_oauth_client_id
      REBASE_GOOGLE_OAUTH_CLIENT_ID = var.hub_public_ids[each.key].google_oauth_client_id
      REBASE_HUB_URL                = "${local.hub[each.key].url}/hub"
      REBASE_MAIL_FROM              = "Rebase <ciao@letsrebase.com>"
      REBASE_PIGRO_API_URL          = local.hub[each.key].crm
      REBASE_POSTHOG_HOST           = "https://eu.i.posthog.com"
      REBASE_POSTHOG_KEY            = var.hub_public_ids[each.key].posthog_key
      REBASE_SIGNUP_URL             = "${local.hub[each.key].url}/"
    },
    var.hub_public_ids[each.key].openai_pixel_id == null ? {} : { REBASE_OPENAI_PIXEL_ID = var.hub_public_ids[each.key].openai_pixel_id },
    each.key != "production" ? {} : merge(local.backup, {
      BACKUP_AT       = "03:15"
      BACKUP_BUCKET   = "rebase-hub-backup"
      BACKUP_HEAD_SQL = "SELECT version_num FROM alembic_version"
      BACKUP_NAME     = "hub"
      PGDATABASE      = "hub"
      PGHOST          = module.platform.platform.postgres.fqdn
      PGUSER          = "hub"
    }),
  )

  secrets = merge(
    { REBASE_DATABASE_URL = "database-url" },
    { for name in local.hub_secrets : name => lower(replace(name, "_", "-")) },
    each.key != "production" ? {} : merge(
      { PGPASSWORD = "hub-role-password" },
      { for name in local.hub_production_secrets : name => lower(replace(name, "_", "-")) },
    ),
  )

  containers = merge(
    {
      edge = { image = each.value["edge"], port = 8080, main = true }
      api = {
        image = each.value["api"]
        port  = 8000
        env   = toset(concat(local.hub_env, local.hub_api_env, each.key == "production" ? ["REBASE_RESEND_WEBHOOK_SECRET"] : [], var.hub_public_ids[each.key].openai_pixel_id == null ? [] : ["REBASE_OPENAI_PIXEL_ID"]))
      }
      mcp = {
        image   = each.value["api"]
        port    = 8001
        command = "uvicorn rebase_mcp.http:app --host 0.0.0.0 --port 8001"
        env     = toset(local.hub_env)
      }
      jobs = {
        image   = each.value["api"]
        port    = 8002
        command = "rebase jobs"
        env     = toset(local.hub_env)
      }
    },
    each.key != "production" ? {} : {
      backup = {
        image   = each.value["backup"]
        command = local.backup_command
        port    = 8003
        env = toset(concat(keys(local.backup), local.backup_secrets, [
          "BACKUP_AT", "BACKUP_BUCKET", "BACKUP_HEAD_SQL", "BACKUP_NAME", "PGDATABASE", "PGHOST", "PGPASSWORD", "PGUSER",
        ]))
      }
    },
  )

  depends_on = [module.hub_database]
}
