# Cloudflare for the platform's zone, as code (ORB-196).
#
# The zone is letsrebase.com, in the company's Cloudflare account since 2026-12-23
# (REB-920), with the backup buckets of r2.tf beside it since REB-922. The token is never
# in this tree: pass it as
#
#   export TF_VAR_rebase_api_token=...      # company account: DNS edit on the zone, R2 edit
#   export TF_VAR_rebase_account_id=...     # company account id, for r2.tf (not a secret)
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
  description = "Cloudflare API token of the company account: Zone:DNS:Edit on letsrebase.com, and Workers R2 Storage:Edit on the account for r2.tf."
  type        = string
  sensitive   = true
}

variable "rebase_account_id" {
  description = "Cloudflare account id of the company account, which holds the zone and the backup buckets. Not a secret."
  type        = string
}

provider "cloudflare" {
  alias     = "rebase"
  api_token = var.rebase_api_token
}
