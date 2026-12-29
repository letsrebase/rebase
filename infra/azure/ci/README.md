# The shared CI machine on Azure

**Described, not applied.** One Spot VM (`Standard_D4as_v6`, Ubuntu 24.04, 64 GB Standard
SSD, resource group `rebase-ci`) running ephemeral self-hosted runners for the **private**
repositories, and a small function that starts it when a job queues and deallocates it
after ten idle minutes. `letsrebase/rebase` is public and stays on hosted runners, for the
reason in `docs/ci-runner-pool.md`.

A job runs here by asking for the pool's label:
`runs-on: [self-hosted, linux, x64, rebase-ci]`.

```
GitHub `workflow_job` webhook  ->  function `webhook`  ->  start the VM
timer, every 5 minutes         ->  function `tick`     ->  start, deallocate, rerun
VM boot, and after each job    ->  registration token from the GitHub App, key in Key Vault
```

No inbound rule, no SSH, no password. The address is static and only for egress.

**Docker is shared, so the Unix user per owner is tidiness, not isolation.** Anyone who can
run a workflow here is root on the machine: they can reach other owners' jobs, the VM's
identity and therefore the App's private key, and do with it everything the App may do on
every repository it is installed on. With the `Administration` permission below that
includes deleting a personal repository. Metadata access is closed to the runner users and
containers, which stops a script that merely probes for it, not one that wants it. Enrol
only owners who trust each other that far.

## The GitHub App, by hand

Create it before the first apply, under the organisation:

| Setting | Value |
|---|---|
| Repository permissions | `Actions` read and write, `Metadata` read |
| For a user account's repository | also `Administration` read and write |
| Organisation permissions | `Self-hosted runners` read and write |
| Subscribe to events | `Workflow job` |
| Webhook | URL: the `webhook_url` output; content type `application/json`; secret: see below |
| Where it can be installed | any account, if `runners` names more than this organisation |

Note its id, generate a private key, install it on each owner for the repositories in
`allowed_repositories` only. In each organisation with a `group`, create that runner group
with public repositories not allowed.

## First apply

The platform (`../platform`) is applied first. With `backend.hcl` from `../bootstrap` and a
`ci.auto.tfvars` (both ignored by git):

```
subscription_id      = "..."
storage_account_name = "..."
github_app_id        = "..."
vault_admins         = { name = "<object id>" }
allowed_repositories = ["letsrebase/point"]
runners = {
  rebase = { url = "https://github.com/letsrebase", group = "private-clients" }
}
```

1. `terraform init -backend-config=backend.hcl`, `terraform apply`. A 403 on the vault's
   secrets is the role not there yet: apply again.
2. The App's key, then delete the file:
   `az keyvault secret set --vault-name rebase-ci-vault --name github-app-private-key --file app.pem`
3. The webhook secret, to paste into the App:
   `az keyvault secret show --vault-name rebase-ci-vault --name github-webhook-secret --query value -o tsv`
4. The controller's code:
   ```
   zip=$(mktemp -d)/controller.zip
   (cd controller && zip -r "$zip" . -x '*__pycache__*')
   az functionapp deployment source config-zip -g rebase-ci -n rebase-ci-controller --src "$zip" --build-remote true
   az functionapp restart -g rebase-ci -n rebase-ci-controller
   ```
   The restart makes it read the two secrets.

Until the key is set the runners retry every 15 seconds and the machine is not
deallocated. Changing the code is step 4 again. Changing `runners` or the runner release
**replaces the VM**, killing whatever it runs.

## Looking inside

```
az vm run-command invoke -g rebase-ci -n rebase-ci-runner --command-id RunShellScript \
  --scripts 'systemctl list-units "gha-*"; journalctl -u "gha-runner-*" -n 50; cloud-init status; df -h /'
```

For a shell, set a throwaway password (`az vm user update -u azureuser -p ...`) and use
`az serial-console connect -g rebase-ci -n rebase-ci-runner`. A machine you start by hand
is deallocated after ten idle minutes; to keep it, set the function app setting
`AzureWebJobs.tick.Disabled=true` and remove it afterwards.

The controller's log is in Application Insights `rebase-ci-controller`.

## What an eviction looks like

Azure deallocates the VM while jobs run. The runner is killed without reporting, so the
jobs stay `in_progress` until GitHub gives up on the runner and fails them ("lost
communication"). The next tick sees a job in progress on a machine that is down, or since
before its last start, and remembers it. Queued jobs start the machine again. Once the run
has finished, its failed jobs are rerun, if every one of them was lost this way, up to the
run's third attempt (a rerun by hand counts too). A job that failed on a live machine is
never rerun, nor is anything else in its run.

In the log: `Reran the jobs ... lost to an eviction`. In Azure: the VM's activity log.
Deallocating or shutting the VM down by hand during a job looks the same and is treated
the same.

## Known limits

- No Spot capacity or quota, no runners: the start is retried every five minutes, GitHub
  drops a job queued for 24 hours, and nothing falls back to a regular VM.
- An eviction is only recovered if a tick runs before GitHub fails the lost job.
- A missed webhook delays a job by up to five minutes.
- While GitHub refuses the App (key missing, App suspended, rate limit) the machine is
  never deallocated.
- One page of 100 runs per repository and status, and 100 jobs per run.
- The disk is one for all jobs: Docker leftovers older than three days are pruned daily.
- The runner updates itself; `runner_version` only says what a new machine starts from.

## Checks

```
python3 -m unittest
terraform fmt -check && terraform validate && terraform test
```

## Cost

About 106 running hours a month, in EUR:

| | |
|---|---|
| VM, Spot, 106 h at 0.0327 | 3.47 |
| Disk, 64 GB Standard SSD | 4.38 |
| Static address, billed all 730 h at 0.0046 | 3.36 |
| **Total** | **11.21** |

Function, storage, vault and logs are cents at this volume.
