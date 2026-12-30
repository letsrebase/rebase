# Azure, as code

Where rebase's products are going to run. **Nothing here is applied yet**: production is on
the origin (`docs/architecture.md` § Where it runs) until each name moves.

## What is where

| Directory | What it declares | Applied by |
|---|---|---|
| `bootstrap/` | the storage account that holds every state file | a founder, once |
| `platform/` | the network, the App Service plan, PostgreSQL, the logs, the alerts, the budget | a founder |
| `apps/` | the hub with the website, the CRM, Documenso, Vaultwarden | a founder |
| `ci/` | the machine private repositories run CI on, and what wakes it | a founder |
| `modules/` | what the roots above are made of, and what other repositories use by commit | nobody |
| `ops/` | the image of the maintenance shell, the only way to the database for a person | a founder |
| `scripts/` | a tunnel to the database, and the copy of an `.env` into a vault | |

One app is `modules/app` (resource group, vault, identities), `modules/database` and
`modules/web-app` (one main container and its sidecars). A product in another repository
keeps its own root there, and either declares a platform of its own with `modules/platform`
or finds an existing one by name with `modules/platform-lookup`. A
client's site that is only files is `modules/static-site`.

**A Web App's sidecars share `localhost`**, so ports differ inside an app, only the main
container is reachable, on 8080, and a container sees only the settings its `env` lists.
Terraform creates an app with the images it is given and then leaves the images alone: the
deploy moves them.

## What it costs

List prices, Sweden Central, read on 2026-12-29 and 2026-12-30, VAT excluded, 730 hours a
month.

| | EUR a month | When the startup credits end |
|---|---|---|
| rebase: App Service B2, every production app and every preview | 24 | 24 |
| rebase: PostgreSQL B1ms with 32 GB | 17 | 15, with a one-year commitment |
| Images, in GitHub's registry | 0 | 0 |
| Rividi, on a platform of its own (`letsrebase/point`) | 54 | 41, with its Redis beside the API and the same commitment |
| CI machine on Spot, about 80 hours | 10 | 10 |
| **Total** | **105** | **90** |

One platform per owner, on purpose: rebase's here, Rividi's in its own repository, one for
the founder-owned products and one for Vera, the last two not described yet and not counted
above. A fault, a restore or a
busy hour of one never reaches another. One shared platform would cost 87 EUR with
everything on it.

**Memory is what decides the plan.** B2 leaves about 2.4 GB. Measured on 2026-12-30, the
hub, the website, the CRM, Documenso and Vaultwarden take 1.5 GB in production and 0.5 GB in
their previews, databases excluded. A deploy runs the old and the new version together, and
the CRM alone is 0.9 GB: that fills the plan with the previews asleep, and does not fit with
them awake. So a preview is stopped when nobody uses it (every night, REB-1214; an `apply`
starts it again until the next one), and the load test comes before production moves. If it
fails, `plan_sku` becomes B3, 23 EUR more, and nothing moves.

**What was compared and left out**, on the same prices:

- PostgreSQL in a container: 40 to 45 EUR on Container Apps, since a disk it can use needs a
  private network and that alone is 23. On a small machine 9, with backups, updates and
  faults on us.
- Everything on one machine of 8 GB with a 128 GB disk: 65 EUR, or 44 and 33 with a commitment of one or three
  years, CI excluded. Credits do not pay for a commitment, so the time to ask again is when
  they end.
- Previews on Container Apps: the same 23 EUR of network, asleep or not.
- CI on Container Apps, without Docker: 15 to 20 EUR.

To grow: `plan_sku` for a bigger plan, `plan_workers` for a second instance, once no app has
an unguarded timer, `postgres_sku` for the database. Each is one line.

## Signing in

`az login`, with the account that owns the subscription. No key, no service principal. The
state is read and written with the same sign-in, and locked while somebody applies.

Values that are not secrets and do not belong in a public repository (object ids,
addresses, the subscription) go in `founders.auto.tfvars` beside each root, ignored by git
and kept in the shared drive.

## First apply

1. **The state.** In `bootstrap/`: `terraform init`, `apply`, write the output `backend` to
   `backend.hcl` in each root. Then add `backend "azurerm" { key = "bootstrap.tfstate" }` to
   its `terraform` block and `terraform init -migrate-state -backend-config=backend.hcl`.
2. **The platform.** In `platform/`: `init -backend-config=backend.hcl`, `apply`.
3. **The shell.** `docker build` and `docker push` of `infra/azure/ops` as
   `ghcr.io/letsrebase/azure-ops:1`, signed in to `ghcr.io` with a token that may write
   packages. A new package is private: make it public on its page. Then `apply` again with
   `ops_image` set to the digest it printed.
4. **The ground under each app.** In `apps/`, with `images` empty.
5. **The databases.** `az webapp ssh --resource-group rebase-platform --name rebase-ops`,
   then the commands of the output `db_create`, one by one. Safe to repeat.
6. **The secrets.** Per environment, by name and without printing a value:

   ```sh
   ssh <origin> cat /opt/hub/.env | scripts/secrets-from-env.sh rebase-hub-prod REBASE_SECRETS_KEY ...
   ```

   Encryption keys and session secrets keep their value, or connected mailboxes break and
   everybody is signed out. A name under `secrets` with no secret behind it reaches the
   container as the literal text `@Microsoft.KeyVault(...)`. **Anybody can guess that text**,
   so a webhook secret or a signing key left unseeded is an open door: every name first, then
   the images.
7. **The GitHub Environments.** The output `github_variables` of `apps/`; none is a secret.
   The deploy signs in with GitHub's own token, and any branch may name an environment in a
   workflow, so each environment is first restricted to what releases it (Settings,
   Environments, Deployment branches and tags): the tag `<project>-v*` for production, `main`
   for a preview.
8. **The apps.** Push the first images, make each new package public on its page (a private
   repository's stay private), then `apply` with their digests in `images`.

A plan with no changes is how each step ends. A first `apply` can stop on a 403 from a new
vault, whose permissions take a minute to spread: run it again. **If it stops after setting a
password and before storing its copy** (the server and `postgres-admin-password`, or
`*-role-password` and its URLs), the two no longer match and nothing says so until `db-create`
or the app is refused: rotate that password as below.

## The images

They are in GitHub's registry (`ghcr.io`), pushed by each repository's own workflow with the
token GitHub gives it. Images are free there, storage and traffic, and [GitHub promises a
month's notice](https://docs.github.com/en/billing/concepts/product-billing/github-packages)
before that changes.

**rebase's are public**, like the code they are built from, so Azure pulls them with no
account. Nothing private may enter one, a build argument included.

**A private repository's need an account to pull them.** GitHub's registry accepts only a
classic token, which reads every package its owner can read. So the token belongs to an
account made for this. An organisation's private package can only be given to its members, so
for Rividi the account joins `letsrebase`, with the role Read on Rividi's packages. The token
has the scope `read:packages`, which opens no code, and no expiry: an expired one is noticed
when an app restarts and cannot come back. `modules/web-app` takes it as `registry_username` and `registry_token`:

```sh
TF_VAR_registry_token=... terraform apply
```

Terraform hands it to Azure and writes it nowhere, so every `apply` needs it.

## The database, for a person

`scripts/tunnel.sh` puts it on `localhost:15432` for as long as it runs. The server has no
public address, so nothing else reaches it: not a runner, not a laptop, not PostHog.

**Rotating a password** (also after adding a URL to a database, which rewrites them all):
`password_version` + 1 on the database
(`postgres_password_version` in `modules/platform` for the administrator), `apply`, `db-create` again,
then make the app read its vault anew, which a restart alone does not:
`az rest --method post --url "<site id>/config/configreferences/appsettings/refresh?api-version=2025-03-01"`.
To delete a database, do it in the shell: Terraform does not own it.

## Moving a name

The order keeps the certificate valid at every moment. Azure issues its own only after the
DNS points to it, so the one in use travels ahead.

1. A day before: lower the record's time to live to 60, add the TXT record `asuid.<name>`
   from the output `names`, add the name to `live` and `apply`.
2. Upload the current certificate and bind it. From the origin's `/etc/letsencrypt/live/`,
   `openssl pkcs12 -export`, then `az webapp config ssl upload` and `ssl bind --ssl-type SNI`.
   Remove the file at once.
3. Check the app on its future name before anybody sees it:
   `curl --resolve <name>:443:<ip> https://<name>/health`.
4. Stop writes on the old side, dump, restore through the tunnel, compare the row counts.
5. Change the record in `infra/cloudflare`: a CNAME to the output's `cname`, or an A record
   for a bare domain. Not proxied, or Azure cannot renew the certificate.
6. Once every resolver has moved, set `managed = true` and `apply`: Azure's certificate
   takes over.
7. The old stack stays stopped and intact for 14 days. The way back is the record, plus a
   dump of whatever was written since.

## The migration

Each step waits for the one before. The cards are in the project "Run production on Azure
from Terraform".

| | Step | Done when |
|---|---|---|
| 1 | The apps fit (below), on the origin, one release at a time | nothing in production depends on the host's nginx, cron or disk |
| 2 | The Azure account opens, through Microsoft for Startups | both founders are owners and the budget alert exists |
| 3 | `bootstrap`, `platform`, `apps` with previews only | the three previews answer from Azure |
| 4 | Production's containers run there with a copy of the data, for three days | memory, connections and CPU credits are written down, and B2 and B1ms are confirmed or changed |
| 5 | A restore is proven, from R2 and from Azure's own backups | one space of the CRM, the hub and the vault came back |
| 6 | Documenso, then the website and the hub, then the CRM | each has been quiet for two days before the next |
| 7 | The founder-owned products, from their own repositories, to a platform of their own | |
| 8 | Vaultwarden, last | it holds what every other step needs |
| 9 | The origin is switched off after 14 quiet days | |

Rividi moves on its own days, onto its own platform (`letsrebase/point`, `infra/azure` and
`docs/adr/0012`), after its store release.

**What the apps need first.** The roots are written for this state, not for today's:

- one nginx image per product (`edge`) that routes to `localhost`, limits and headers
  included, and one command that runs a product's jobs (`rebase jobs`, `pigrocrm jobs`);
- migrations that run when the API starts, as the hub's do and the CRM's do not, and that the
  version still serving can live with;
- **no request over 230 seconds**: App Service cuts it there. The anonymous CV (330), and
  the CRM's import, upload, classification and MCP routes (300) allow more today;
- the backup image on PostgreSQL 18, since version 17 of `pg_dump` refuses a newer server,
  and able to work without a superuser: only the databases its role owns, no role passwords,
  and past the row security the CRM forces on their owner;
- the CRM's registry and spaces named by environment (`PIGROCRM_DATABASE_NAMESPACE`): both
  environments share a server, and today both would open the same databases;
- pools small enough for the limits of `db_create`;
- the visitor's address from `X-Client-IP`: App Service writes a port into `X-Forwarded-For`,
  which no limit per address would match;
- Vaultwarden on PostgreSQL, with its branding inside the image;
- PostHog's warehouse fed by a nightly export: its tunnel ends at a server that will be gone.

## Checking a change

```sh
terraform fmt -check -recursive infra/azure
(cd infra/azure/apps && terraform init -backend=false && terraform validate && terraform test)
bash infra/azure/ops/test.sh
```

The tests plan against invented Azure answers and need no account; `ops/test.sh` needs
Docker and runs `db-create` on a real PostgreSQL 18 whose administrator is no superuser.
They do not prove that Azure accepts a plan: only the first `apply` does. Two things to look
at there: whether a sidecar can ask for the app's identity, which would let every container
of an app read its whole vault, and that `appSettings` change on a later `apply`.
