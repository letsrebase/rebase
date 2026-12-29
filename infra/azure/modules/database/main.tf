# The password and the connection URLs of one database, in the app's vault. The database and
# its role are SQL, which Terraform cannot run from outside the network: `db-create`, in the
# maintenance shell, makes both from the password written here (infra/azure/ops/README.md).

terraform {
  required_version = ">= 1.11"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }
}

variable "app" {
  description = "The `app` output of modules/app."
  type = object({
    environment = string
    vault       = object({ id = string, name = string })
    tags        = map(string)
  })
}

variable "platform" {
  description = "The `platform` output of modules/platform or modules/platform-lookup."
  type = object({
    postgres         = object({ id = string, fqdn = string })
    ops_principal_id = string
  })
}

variable "name" {
  description = "Database and role name."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{1,62}$", var.name))
    error_message = "Use lowercase letters, digits and underscores."
  }
}

variable "urls" {
  description = "Vault secret name to URL scheme. SQLAlchemy wants postgresql+psycopg, most others postgresql."
  type        = map(string)
  default     = { database-url = "postgresql" }
}

variable "password_version" {
  description = "Raise it to rotate the password, then run db-create again and restart the app."
  type        = number
  default     = 1
}

# Letters and digits only: the same value goes inside a URL.
ephemeral "random_password" "role" {
  length  = 40
  special = false
}

resource "azurerm_key_vault_secret" "password" {
  name             = "${replace(var.name, "_", "-")}-role-password"
  key_vault_id     = var.app.vault.id
  value_wo         = ephemeral.random_password.role.result
  value_wo_version = var.password_version
  tags             = var.app.tags
}

resource "azurerm_key_vault_secret" "url" {
  for_each         = var.urls
  name             = each.key
  key_vault_id     = var.app.vault.id
  value_wo         = "${each.value}://${var.name}:${ephemeral.random_password.role.result}@${var.platform.postgres.fqdn}:5432/${var.name}?sslmode=require"
  value_wo_version = var.password_version
  tags             = var.app.tags
}

# The shell reads this one secret to make the role, and nothing else of the vault.
resource "azurerm_role_assignment" "ops_password" {
  scope                = azurerm_key_vault_secret.password.resource_versionless_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = var.platform.ops_principal_id
}

output "db_create" {
  description = "What to run once in the maintenance shell, adding the flags the role needs."
  value       = "db-create ${var.name} ${azurerm_key_vault_secret.password.versionless_id}"
}
