# The records of the company zone, created by `terraform apply` on 2026-12-23 (REB-920).
# They are in this state already; the file is what lets a fresh clone rebuild the state
# without touching a record. A new record gets an import block here once it exists.

import {
  to       = cloudflare_dns_record.rebase_apex_a
  id       = "6499da9a4b848479e7712c855a714ea4/3e19eeeec3ad6e9d15aabd5caf7765b9"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_pigro_a
  id       = "6499da9a4b848479e7712c855a714ea4/2ba7c7b9093bf6a1552a5f03dda24107"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_preview_a
  id       = "6499da9a4b848479e7712c855a714ea4/dcedd9c4e5ee9056b2d01cf928bfc214"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_preview_pigro_a
  id       = "6499da9a4b848479e7712c855a714ea4/f6591f3b9976cf14d1f7b846d2518e8b"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_rsend_cname
  id       = "6499da9a4b848479e7712c855a714ea4/ce76b59068fc00aab7f28900b6fb5d9d"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_www_cname
  id       = "6499da9a4b848479e7712c855a714ea4/14905a8742da2ea8047bad0c8643e383"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_send_mx
  id       = "6499da9a4b848479e7712c855a714ea4/3025d1ae8fb9e625c9b42e6a12d5bbc6"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_dmarc_txt
  id       = "6499da9a4b848479e7712c855a714ea4/4b31f24cb5e6a761ebe7d43a5b31ed01"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_resend_domainkey_txt
  id       = "6499da9a4b848479e7712c855a714ea4/2d28ffa4a6a4b804fd9484bac0b31d68"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_send_txt
  id       = "6499da9a4b848479e7712c855a714ea4/11c8f935fda5976b149e73510b746f13"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_apex_google_site_verification_txt
  id       = "6499da9a4b848479e7712c855a714ea4/544c272114ecdef032f34a42c27001bd"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_google_workspace_mx
  id       = "6499da9a4b848479e7712c855a714ea4/4c69b5356f42a54a8857dc6fdf4a053c"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_google_workspace_domainkey_txt
  id       = "6499da9a4b848479e7712c855a714ea4/0ffb9f7508f056412bb056d604302b5a"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_google_workspace_spf_txt
  id       = "6499da9a4b848479e7712c855a714ea4/148c9a31b83db7350df1e95b0cd8bb46"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_google_workspace_site_verification_txt
  id       = "6499da9a4b848479e7712c855a714ea4/d40e24f04bb085eaa0e58590ea5fed61"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_links_cname
  id       = "6499da9a4b848479e7712c855a714ea4/ecd245cd62d4d6ca49188d6aa3aec258"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_firma_a
  id       = "6499da9a4b848479e7712c855a714ea4/d5882db19ec46ae837a64fc50c11e799"
  provider = cloudflare.rebase
}

import {
  to       = cloudflare_dns_record.rebase_vault_a
  id       = "6499da9a4b848479e7712c855a714ea4/3536df422a8e7f9f387fe7bf48f9f1d5"
  provider = cloudflare.rebase
}
