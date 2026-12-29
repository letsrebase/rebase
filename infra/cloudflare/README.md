# Cloudflare DNS, as code

The DNS of the platform's zone, `letsrebase.com`, described in Terraform (ORB-196).
Until 2026-09-14 every record was typed into Cloudflare's panel or sent with `curl`; the
migration to `letsrebase.com` (ORB-193, `docs/migrations/2026-09-14-letsrebase.md`) was
the last time. From here on a record is a resource in `rebase.tf`, and `terraform plan`
says whether the panel and the repository still agree. The platform's first zone,
`joinorbiters.com`, was described here too until 2026-10-20 (REB-670), when its
redirects were retired and its files went; that zone was in another personal Cloudflare account,
which no token on the devbox reached.

The zone is in the company's Cloudflare account since 2026-12-23 (REB-920): `apply`
created the eighteen records there, in a zone added by hand, while the zone of the
account it lived in before kept answering for the domain. The registration follows under
REB-921, and the backup buckets under REB-922; until then `r2.tf` reaches them in the
previous account through its own provider. Until the registration moves, the previous
account's zone is the one that resolves, so a record change applied here reaches nobody:
no record changes until then.

## Running it

Two tokens, both variables read from the environment and never written here: the company
account's, scoped to the zone with *Zone → DNS → Edit*, and the previous account's, with
*Account → Workers R2 Storage → Edit*, for `r2.tf` only:

```sh
export TF_VAR_rebase_api_token=...           # company account, letsrebase.com DNS
export TF_VAR_previous_api_token=...         # previous account, R2, for r2.tf
export TF_VAR_previous_account_id=...        # previous account's id, for r2.tf (not a secret)
cd infra/cloudflare
terraform init
terraform plan        # nothing to do is the expected answer
```

`r2.tf` is not DNS: the private buckets of the backups, one per project so that a
project's key pair reaches its own backups only. `rebase-vaultwarden-backup` holds
Vaultwarden's (REB-648); `rebase-hub-backup` holds the hub's, Documenso's database under
`documenso/` (REB-715) and the hub's own under `hub/` (REB-717), since REB-716;
`rebase-pigrocrm-backup` holds the CRM's under `pigrocrm/`, since 2026-12-29 (before, they
were in the hub's bucket). Each prefix has a ninety-day expiry rule and a thirty-day lock.
They live in the company account since REB-922 and need its token and id above. The
S3 access key a backup uploads with is made in the dashboard (R2, Manage API tokens,
Create Account API token, Object Read and Write, that one bucket) and is a GitHub
Environment secret, never a Terraform output. The devbox's Terraform token cannot mint
one: `GET /accounts/<id>/tokens` answers it 9109 Unauthorized (2026-10-21), and the
dashboard refuses the same call made from a script, so it is the form, by hand.
The expiry resource cannot be imported in provider 5.25.0, so a checkout without the state
that made it plans to create it, which sets the same rules on the bucket again.
Documenso's objects written to Vaultwarden's bucket before REB-716 were deleted by hand
once the first one landed in the hub's bucket; no rule covers `documenso/` there any more.

A change is a change to a `.tf` file, a `plan` read twice, an `apply`, and the commit
that ships the file. Never the panel first: a record changed by hand is drift, and the
next `plan` proposes to undo it.

**A record that does not exist yet**: a new `cloudflare_dns_record` block in
`rebase.tf`, then the sequence above.

**A record that already exists in the panel**: the resource block, an
`import` block in `rebase-imports.tf` naming its id (`GET
/zones/{zone}/dns_records` against the zone's token returns it), then `plan`: no
changes is the proof the import is correct, before the first `apply`.

**Before committing either**: the resource count and the import count must match, once
every record in the zone already exists in the panel:
`grep -c '^resource "cloudflare_dns_record"' rebase.tf` against
`grep -c '^  to ' rebase-imports.tf` (eighteen and eighteen on 2026-10-20).
`terraform plan` does not fail on a resource with no import, it just proposes to create
it, and that silence is exactly how the two Google Search Console TXT records (REB-195)
shipped with a resource block and no import block for eight days.

## The state

The state is a local `terraform.tfstate`, ignored by git, on the machine that ran the
last `apply`. That is acceptable while one person runs this, because the state holds
nothing that is not in Cloudflare and the `*-imports.tf` files rebuild it from nothing:
`rebase.tf` declares eighteen records, and on a fresh clone `terraform init &&
terraform apply` imports them into a new state and changes none (REB-702: 18 to
import, nothing else). A state made before 2026-12-23 holds the records under the
previous zone's ids: `terraform state rm` every `cloudflare_dns_record` before the next
`plan`, which would otherwise propose to replace them, and the import blocks take the
company zone's ones. A state made before 2026-10-20 may still hold the
`cloudflare_dns_record.orbiters_*` resources of the retired zone: `terraform state rm`
them before the next `plan`, which would otherwise ask for the provider that is gone;
removing them from the state touches no record. When a second person needs to run
this, the decision to take is a remote backend, not a copied file.

## What is not here

The zone itself (created once, by hand), the Resend domain (one resource, a community
provider: not worth the dependency), the host's nginx (`projects/*/deploy`), and the
records Cloudflare manages for itself.
