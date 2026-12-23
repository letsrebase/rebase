# Cloudflare for the platform's zone, as code (ORB-196).
#
# The zone is letsrebase.com, in the company's Cloudflare account since 2026-12-23
# (REB-920). The backup buckets of r2.tf are still in the account the zone lived in
# before, reached through the `previous` provider below until REB-922 moves them. No
# token is ever in this tree: pass them as
#
#   export TF_VAR_rebase_api_token=...      # company account: DNS edit on the zone
#   export TF_VAR_previous_api_token=...    # previous account: R2 edit, for r2.tf only
#   export TF_VAR_previous_account_id=...   # previous account id (not a secret)
#
# The state is local and ignored by git (see .gitignore here). The import blocks in
# `*-imports.tf` make it reproducible from nothing: on a fresh clone `terraform init &&
# terraform apply` reads every record and both buckets into a new state and writes the
# expiry rules again, which cannot be imported, without changing anything (see README.md).

terraform {
  required_version = ">= 1.5"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.0"
    }
  }
}

variable "rebase_api_token" {
  description = "Cloudflare API token of the company account: Zone:DNS:Edit on letsrebase.com, and Workers R2 Storage:Edit on the account once REB-922 moves the buckets there."
  type        = string
  sensitive   = true
}

variable "previous_api_token" {
  description = "Cloudflare API token of the account the zone lived in before 2026-12-23, with Workers R2 Storage:Edit, for the backup buckets in r2.tf until REB-922 moves them."
  type        = string
  sensitive   = true
}

variable "previous_account_id" {
  description = "Cloudflare account id of the account the zone lived in before 2026-12-23, which still holds the backup buckets. Not a secret."
  type        = string
}

provider "cloudflare" {
  alias     = "rebase"
  api_token = var.rebase_api_token
}

provider "cloudflare" {
  alias     = "previous"
  api_token = var.previous_api_token
}
