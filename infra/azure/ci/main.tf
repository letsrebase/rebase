# The shared CI machine of the private repositories: a Spot VM of ephemeral runners, and the
# function that runs it only while there are jobs (README.md).

terraform {
  required_version = ">= 1.11"

  backend "azurerm" {
    key = "ci.tfstate"
  }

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

provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id
  storage_use_azuread             = true
  resource_provider_registrations = "none"
  resource_providers_to_register = [
    "Microsoft.App",
    "Microsoft.Compute",
    "Microsoft.Insights",
    "Microsoft.KeyVault",
    "Microsoft.ManagedIdentity",
    "Microsoft.Network",
    "Microsoft.Storage",
    "Microsoft.Web",
  ]
}

variable "subscription_id" {
  description = "Subscription everything lives in. Not a secret."
  type        = string
}

variable "runners" {
  description = <<-TEXT
    Owner name (also its Unix user) to where its runners register: an organisation's URL, or a
    repository's for a user account, which has no organisation runners. `group` is a runner
    group of the organisation, `labels` are added to self-hosted, linux, x64 and the pool's.
  TEXT
  type = map(object({
    url    = string
    group  = optional(string, "")
    labels = optional(set(string), [])
    slots  = optional(number, 3)
  }))

  validation {
    condition = alltrue([for name in keys(var.runners) :
      can(regex("^[a-z][a-z0-9-]{0,19}$", name)) && !contains(["azureuser", "backup", "docker", "games", "mail", "news", "root", "sync", "sys"], name)
    ])
    error_message = "An owner name is a new Unix user: lowercase, digits and hyphens, 20 at most."
  }

  validation {
    condition = alltrue([for r in values(var.runners) :
      can(regex("^https://github\\.com/[A-Za-z0-9-]+(/[A-Za-z0-9_.-]+)?$", r.url))
    ])
    error_message = "A runner URL is https://github.com/<org> or https://github.com/<owner>/<repo>."
  }

  validation {
    condition = alltrue([for r in values(var.runners) :
      can(regex("^[A-Za-z0-9 _.-]*$", r.group)) && (r.group == "" || !strcontains(trimprefix(r.url, "https://github.com/"), "/"))
    ])
    error_message = "Only an organisation has runner groups."
  }

  validation {
    condition     = alltrue(flatten([for r in values(var.runners) : [for label in r.labels : can(regex("^[A-Za-z0-9_.-]+$", label))]]))
    error_message = "A label is letters, digits, dots, underscores and hyphens."
  }

  validation {
    condition     = alltrue([for r in values(var.runners) : r.slots >= 1 && r.slots == floor(r.slots)])
    error_message = "Slots is a whole number, 1 or more."
  }
}

variable "allowed_repositories" {
  description = "Private repositories whose jobs may start the machine, as owner/repo. Each needs exactly one entry of `runners`."
  type        = set(string)

  validation {
    condition     = alltrue([for repo in var.allowed_repositories : can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$", repo))])
    error_message = "A repository is owner/repo."
  }
}

variable "github_app_id" {
  description = "Id of the GitHub App (README). Not a secret; its private key goes into the vault by hand."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9.]+$", var.github_app_id))
    error_message = "The App's id or client id."
  }
}

variable "vault_admins" {
  description = "Object ids of the people who may read and write this vault, name to id."
  type        = map(string)
}

variable "storage_account_name" {
  description = "The controller's storage account: global, 3 to 24 lowercase letters and digits."
  type        = string
}

variable "vault_name" {
  description = "Key Vault name, global."
  type        = string
  default     = "rebase-ci-vault"
}

variable "function_app_name" {
  description = "Function app name, global: it is the host of the webhook URL."
  type        = string
  default     = "rebase-ci-controller"
}

variable "pool_label" {
  description = "Label a job asks for in `runs-on` to run on this machine."
  type        = string
  default     = "rebase-ci"

  validation {
    condition     = can(regex("^[a-z0-9-]{1,20}$", var.pool_label))
    error_message = "Lowercase letters, digits and hyphens, 20 at most."
  }
}

variable "vm_size" {
  description = "A size that boots from NVMe, as the v6 series do."
  type        = string
  default     = "Standard_D4as_v6"
}

variable "runner_version" {
  description = "Release of actions/runner installed at first boot. The runner updates itself afterwards."
  type        = string
  default     = "2.339.1"
}

variable "runner_sha256" {
  description = "SHA-256 of actions-runner-linux-x64-<version>.tar.gz, from the release notes."
  type        = string
  default     = "54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f"

  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.runner_sha256))
    error_message = "Sixty-four hexadecimal digits."
  }
}

locals {
  name     = "rebase-ci"
  location = module.platform.platform.location
  tags     = { managed_by = "terraform", platform = "rebase", product = "ci" }
  vm_name  = "${local.name}-runner"
  labels = { for name, r in var.runners : name => distinct(concat(
    ["self-hosted", "linux", "x64", var.pool_label], sort([for label in r.labels : lower(label)]),
  )) }

  # "org" or "owner/repo", lowercase.
  paths = { for name, r in var.runners : name => lower(trimprefix(r.url, "https://github.com/")) }
  covering = {
    for repo in var.allowed_repositories : lower(repo) => [
      for name, path in local.paths : name if contains([lower(repo), split("/", lower(repo))[0]], path)
    ]
  }
}

module "platform" {
  source = "../modules/platform-lookup"
  name   = "rebase"
}

resource "azurerm_resource_group" "this" {
  name     = local.name
  location = local.location
  tags     = local.tags
}

output "webhook_url" {
  description = "Webhook URL of the GitHub App."
  value       = "https://${azurerm_function_app_flex_consumption.controller.default_hostname}/api/webhook"
}

output "runs_on" {
  description = "`runs-on` of a job for this machine."
  value       = ["self-hosted", "linux", "x64", var.pool_label]
}

output "egress_ip" {
  description = "Address the jobs come from."
  value       = azurerm_public_ip.runner.ip_address
}
