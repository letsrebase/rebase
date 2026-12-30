# The company's password manager, on PostgreSQL. Production only, and the last to move:
# it holds what every other move needs.

locals {
  vaultwarden_settings = {
    # Attachments, sends and the keys that keep everybody signed in.
    DATA_FOLDER = "/home/data"
    # Its own default is 10, over the 5 of its role, one of which is for the backup.
    DATABASE_MAX_CONNS  = "4"
    DOMAIN              = "https://vault.letsrebase.com"
    INVITATIONS_ALLOWED = "true"
    INVITATION_ORG_NAME = "Rebase Password Manager"
    IP_HEADER           = "X-Client-IP"
    ORG_CREATION_USERS  = join(",", var.vaultwarden_org_creators)
    ORG_GROUPS_ENABLED  = "false"
    ROCKET_PORT         = "8080"
    SIGNUPS_ALLOWED     = "false"
    SMTP_EMBED_IMAGES   = "false"
    SMTP_FROM           = "vault@letsrebase.com"
    SMTP_FROM_NAME      = "Rebase Password Manager"
    SMTP_HOST           = "smtp.resend.com"
    SMTP_PORT           = "587"
    SMTP_SECURITY       = "starttls"
    SMTP_USERNAME       = "resend"
  }
}

variable "vaultwarden_org_creators" {
  description = "Addresses that may create an organisation."
  type        = list(string)
}

module "vaultwarden" {
  source = "../modules/app"

  product      = "vault"
  environment  = "production"
  platform     = module.platform.platform
  registry_id  = data.azurerm_container_registry.this.id
  vault_admins = var.founders
  github       = { subject_prefix = local.repository, environment = "vaultwarden-production" }
}

module "vaultwarden_database" {
  source = "../modules/database"

  app      = module.vaultwarden.app
  platform = module.platform.platform
  name     = "vaultwarden"
}

module "vaultwarden_site" {
  for_each = local.images.vaultwarden
  source   = "../modules/web-app"

  app                  = module.vaultwarden.app
  platform             = module.platform.platform
  health_path          = "/alive"
  hostnames            = local.live.vaultwarden[each.key].hostnames
  managed_certificates = local.live.vaultwarden[each.key].managed ? local.live.vaultwarden[each.key].hostnames : []

  settings = merge(local.vaultwarden_settings, local.backup, {
    BACKUP_AT       = "03:30"
    BACKUP_BUCKET   = "rebase-vaultwarden-backup"
    BACKUP_HEAD_SQL = "SELECT max(version) FROM __diesel_schema_migrations"
    BACKUP_NAME     = "vaultwarden"
    PGDATABASE      = "vaultwarden"
    PGHOST          = module.platform.platform.postgres.fqdn
    PGUSER          = "vaultwarden"
  })

  secrets = merge(
    { DATABASE_URL = "database-url", PGPASSWORD = "vaultwarden-role-password", SMTP_PASSWORD = "smtp-password" },
    { for name in local.backup_secrets : name => lower(replace(name, "_", "-")) },
  )

  containers = {
    vaultwarden = {
      image = each.value["vaultwarden"]
      port  = 8080
      main  = true
      env   = toset(concat(keys(local.vaultwarden_settings), ["DATABASE_URL", "SMTP_PASSWORD"]))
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

  depends_on = [module.vaultwarden_database]
}
