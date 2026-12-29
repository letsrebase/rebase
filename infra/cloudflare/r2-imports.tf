# The buckets exist in the company account since the apply of 2026-12-23 (REB-922); they
# were first made by REB-648 (Vaultwarden's) and REB-716 (the hub's) in the account the
# zone lived in before. PigroCRM's was made there by the apply of 2026-12-29 (REB-922),
# when its dumps left the hub's bucket. The lifecycle rules have no import in provider
# 5.25.0, so a checkout without state plans to create them again, which writes the same
# rules onto the buckets.
import {
  to       = cloudflare_r2_bucket.rebase_vaultwarden_backup
  id       = "43112c24ce82f115d22f42b328aa4b91/rebase-vaultwarden-backup/default"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_r2_bucket.rebase_hub_backup
  id       = "43112c24ce82f115d22f42b328aa4b91/rebase-hub-backup/default"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_r2_bucket.rebase_pigrocrm_backup
  id       = "43112c24ce82f115d22f42b328aa4b91/rebase-pigrocrm-backup/default"
  provider = cloudflare.rebase
}
