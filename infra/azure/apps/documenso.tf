# Documenso signs for the hub and the CRM. Production only: the previews sign on it.

locals {
  documenso_secrets = [
    "NEXTAUTH_SECRET",
    "NEXT_PRIVATE_ENCRYPTION_KEY",
    "NEXT_PRIVATE_ENCRYPTION_SECONDARY_KEY",
    "NEXT_PRIVATE_RESEND_API_KEY",
    "NEXT_PRIVATE_SIGNING_LOCAL_FILE_CONTENTS",
    "NEXT_PRIVATE_SIGNING_PASSPHRASE",
  ]
  documenso_settings = {
    DOCUMENSO_DISABLE_TELEMETRY         = "true"
    NEXT_PRIVATE_ALLOWED_SIGNUP_DOMAINS = "letsrebase.com"
    NEXT_PRIVATE_INTERNAL_WEBAPP_URL    = "http://localhost:8080"
    NEXT_PRIVATE_SIGNING_TRANSPORT      = "local"
    NEXT_PRIVATE_SMTP_FROM_ADDRESS      = "ciao@letsrebase.com"
    NEXT_PRIVATE_SMTP_FROM_NAME         = "rebase"
    NEXT_PRIVATE_SMTP_TRANSPORT         = "resend"
    NEXT_PUBLIC_DISABLE_SIGNUP          = "true"
    NEXT_PUBLIC_UPLOAD_TRANSPORT        = "database"
    NEXT_PUBLIC_WEBAPP_URL              = "https://firma.letsrebase.com"
    PORT                                = "8080"
  }
}

module "documenso" {
  source = "../modules/app"

  product      = "documenso"
  environment  = "production"
  platform     = module.platform.platform
  registry_id  = data.azurerm_container_registry.this.id
  vault_admins = var.founders
  github       = { subject_prefix = local.repository, environment = "documenso-production" }
}

module "documenso_database" {
  source = "../modules/database"

  app      = module.documenso.app
  platform = module.platform.platform
  name     = "documenso"
}

module "documenso_site" {
  for_each = local.images.documenso
  source   = "../modules/web-app"

  app                  = module.documenso.app
  platform             = module.platform.platform
  health_path          = "/api/health"
  hostnames            = local.live.documenso[each.key].hostnames
  managed_certificates = local.live.documenso[each.key].managed ? local.live.documenso[each.key].hostnames : []

  settings = merge(local.documenso_settings, local.backup, {
    BACKUP_AT       = "03:45"
    BACKUP_BUCKET   = "rebase-hub-backup"
    BACKUP_HEAD_SQL = "SELECT migration_name FROM _prisma_migrations ORDER BY finished_at DESC NULLS LAST, migration_name DESC LIMIT 1"
    BACKUP_NAME     = "documenso"
    PGDATABASE      = "documenso"
    PGHOST          = module.platform.platform.postgres.fqdn
    PGUSER          = "documenso"
  })

  secrets = merge(
    {
      NEXT_PRIVATE_DATABASE_URL        = "database-url"
      NEXT_PRIVATE_DIRECT_DATABASE_URL = "database-url"
      PGPASSWORD                       = "documenso-role-password"
    },
    { for name in concat(local.documenso_secrets, local.backup_secrets) : name => lower(replace(name, "_", "-")) },
  )

  containers = {
    documenso = {
      image = each.value["documenso"]
      port  = 8080
      main  = true
      env   = toset(concat(keys(local.documenso_settings), local.documenso_secrets, ["NEXT_PRIVATE_DATABASE_URL", "NEXT_PRIVATE_DIRECT_DATABASE_URL"]))
    }
    backup = {
      image   = each.value["backup"]
      command = local.backup_command
      port    = 8003
      env = toset(concat(keys(local.backup), local.backup_secrets, [
        "BACKUP_AT", "BACKUP_BUCKET", "BACKUP_HEAD_SQL", "BACKUP_NAME", "PGDATABASE", "PGHOST", "PGPASSWORD", "PGUSER",
      ]))
    }
  }

  depends_on = [module.documenso_database]
}
