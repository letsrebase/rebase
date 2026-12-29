# rebase's four products on the shared platform. One file per product; each environment has
# its own resource group, vault, identity and database role.
#
# An environment's Web App exists once `images` names its containers. Until then only the
# ground under it does, which is what the first image push needs.

terraform {
  required_version = ">= 1.11"

  backend "azurerm" {
    key = "apps.tfstate"
  }

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
    azapi = {
      source  = "azure/azapi"
      version = "~> 2.14"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id
  resource_provider_registrations = "none"
}

provider "azapi" {
  subscription_id = var.subscription_id
}

variable "subscription_id" {
  description = "Subscription everything lives in. Not a secret."
  type        = string
}

variable "registry_name" {
  description = "Container registry, as in platform/."
  type        = string
}

variable "founders" {
  description = "Object ids of the people who may read the vaults, name to id."
  type        = map(string)
}

variable "backup" {
  description = "Where the nightly dumps go: the Cloudflare account id and the certificates they are encrypted for, as one line of base64. Neither is a secret."
  type = object({
    r2_account_id = string
    cert_b64      = string
  })
}

variable "images" {
  description = <<-TEXT
    Product, environment, container, image by digest. What a Web App is first created with:
    from then on the deploy workflow moves the images and Terraform leaves them alone.
  TEXT
  type        = map(map(map(string)))
  default     = {}
}

variable "live" {
  description = <<-TEXT
    Product and environment to the names it answers on, with `managed` true once the DNS
    points here (README, Moving a name).
  TEXT
  type = map(map(object({
    hostnames = set(string)
    managed   = optional(bool, false)
  })))
  default = {}
}

locals {
  # What GitHub calls letsrebase/rebase in its tokens.
  repository   = "repo:letsrebase@326433447/rebase@1363736686"
  environments = toset(["production", "preview"])

  images = { for product in ["hub", "pigrocrm", "documenso", "vaultwarden"] : product => lookup(var.images, product, {}) }
  live = {
    for product in ["hub", "pigrocrm", "documenso", "vaultwarden"] : product => {
      for environment in local.environments : environment =>
      try(var.live[product][environment], { hostnames = toset([]), managed = false })
    }
  }

  # What every nightly dump shares. Each product has its own bucket and key pair (r2.tf).
  # The backup image is PostgreSQL's own with our scripts: unless told, it starts a server.
  backup_command = "/bin/bash /scripts/backup-loop.sh"

  backup = {
    BACKUP_S3_ENDPOINT = "https://${var.backup.r2_account_id}.r2.cloudflarestorage.com"
    BACKUP_CERT_B64    = var.backup.cert_b64
  }
  backup_secrets = ["BACKUP_ACCESS_KEY_ID", "BACKUP_SECRET_ACCESS_KEY", "BACKUP_PING_URL"]
}

module "platform" {
  source = "../modules/platform-lookup"
  name   = "rebase"
}

data "azurerm_container_registry" "this" {
  name                = var.registry_name
  resource_group_name = "rebase-registry"
}

output "github_variables" {
  description = "Variables of each GitHub Environment."
  value = merge(
    { for environment, app in module.hub : "hub-${environment}" => app.github_variables },
    { for environment, app in module.pigrocrm : "pigrocrm-${environment}" => app.github_variables },
    { documenso-production = module.documenso.github_variables, vaultwarden-production = module.vaultwarden.github_variables },
  )
}

output "db_create" {
  description = "Run once each in the maintenance shell."
  value = merge(
    { for environment, database in module.hub_database : "hub-${environment}" => "${database.db_create} --limit ${local.hub[environment].connections}" },
    # The CRM opens one database per space, and the roles that go with them.
    { for environment, database in module.pigrocrm_database : "pigrocrm-${environment}" => "${database.db_create} --limit ${local.pigrocrm[environment].connections} --creates-databases" },
    { documenso = "${module.documenso_database.db_create} --limit 10", vaultwarden = "${module.vaultwarden_database.db_create} --limit 5" },
  )
}

output "names" {
  description = "Per Web App: CNAME target, A record target, and the value of its asuid TXT records."
  value = {
    for name, site in merge(
      { for environment, site in module.hub_site : "hub-${environment}" => site },
      { for environment, site in module.pigrocrm_site : "pigrocrm-${environment}" => site },
      { for environment, site in module.documenso_site : "documenso-${environment}" => site },
      { for environment, site in module.vaultwarden_site : "vaultwarden-${environment}" => site },
      ) : name => {
      cname = site.default_hostname
      a     = site.inbound_ip
      asuid = site.domain_verification_id
    }
  }
}
