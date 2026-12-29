# The machine. Nothing may connect to it: run-command and the serial console are the way in.

locals {
  # Azure insists on a key. This one is the SHA-256 of "rebase-ci: nobody holds the private half
  # 0" read as an ed25519 point, so no private half was ever made.
  unused_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKY81zrfiXNwL2JXT7iJCU24iut4xLxwKI/MRWKjPuXE"

  # One runner unit template per owner, its instances are the slots. KillSignal: a shutdown,
  # an eviction included, must not let the runner report its job as failed, because a job left
  # in progress is how the controller tells an eviction from a failure.
  runner_units = [for name, r in var.runners : {
    path    = "/etc/systemd/system/gha-runner-${name}@.service"
    content = <<-UNIT
      [Unit]
      Description=GitHub runner %i of ${name}
      After=network-online.target docker.service gha-imds-block.service
      Wants=network-online.target
      Requires=gha-imds-block.service
      StartLimitIntervalSec=0

      [Service]
      User=${name}
      WorkingDirectory=/home/${name}/runner-%i
      ExecStartPre=+/usr/local/sbin/gha-register ${name} %i
      ExecStart=/home/${name}/runner-%i/run.sh
      Restart=always
      RestartSec=15
      KillSignal=SIGKILL

      [Install]
      WantedBy=multi-user.target
    UNIT
  }]

  owner_files = [for name, r in var.runners : {
    path    = "/etc/gha-runner/owners/${name}.env"
    content = <<-ENV
      URL="${r.url}"
      API_PATH="${strcontains(local.paths[name], "/") ? "repos" : "orgs"}/${local.paths[name]}"
      GROUP="${r.group}"
      LABELS="${join(",", concat([var.pool_label], sort(r.labels)))}"
      SLOTS="${r.slots}"
    ENV
  }]

  cloud_config = {
    package_update = true
    packages       = ["docker.io", "docker-buildx", "docker-compose-v2", "jq", "unzip", "zip"]
    write_files = concat(
      [
        {
          path    = "/etc/gha-runner/pool.env"
          content = <<-ENV
            POOL="${var.pool_label}"
            APP_ID="${var.github_app_id}"
            CLIENT_ID="${azurerm_user_assigned_identity.runner.client_id}"
            VAULT_URI="${azurerm_key_vault.this.vault_uri}"
            KEY_SECRET="${azurerm_key_vault_secret.app_key.name}"
            RUNNER_VERSION="${var.runner_version}"
            RUNNER_SHA256="${var.runner_sha256}"
          ENV
        },
        { path = "/usr/local/sbin/gha-setup", permissions = "0755", content = file("${path.module}/vm/setup.sh") },
        { path = "/usr/local/sbin/gha-register", permissions = "0755", content = file("${path.module}/vm/register.sh") },
        {
          path    = "/etc/systemd/system/gha-imds-block.service"
          content = <<-UNIT
            [Unit]
            Description=Jobs do not reach the machine's identity
            After=docker.service
            Requires=docker.service

            [Service]
            Type=oneshot
            RemainAfterExit=yes
            ExecStart=/usr/sbin/iptables -I OUTPUT -d 169.254.169.254 -m owner ! --uid-owner 0 -j REJECT
            ExecStart=/usr/sbin/iptables -I DOCKER-USER -d 169.254.169.254 -j REJECT

            [Install]
            WantedBy=multi-user.target
          UNIT
        },
        {
          path    = "/etc/systemd/system/gha-prune.service"
          content = <<-UNIT
            [Unit]
            Description=Drop Docker leftovers of old jobs
            After=docker.service

            [Service]
            Type=oneshot
            ExecStart=/usr/bin/docker system prune -af --filter until=72h
          UNIT
        },
        {
          path    = "/etc/systemd/system/gha-prune.timer"
          content = <<-UNIT
            [Timer]
            OnBootSec=10min
            OnUnitActiveSec=24h

            [Install]
            WantedBy=timers.target
          UNIT
        },
      ],
      local.owner_files,
      local.runner_units,
    )
    runcmd = [["/usr/local/sbin/gha-setup"]]
  }
}

resource "azurerm_user_assigned_identity" "runner" {
  name                = "${local.name}-runner"
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

# The App's key and nothing else of the vault.
resource "azurerm_role_assignment" "runner_app_key" {
  scope                = azurerm_key_vault_secret.app_key.resource_versionless_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.runner.principal_id
}

resource "azurerm_virtual_network" "this" {
  name                = "${local.name}-network"
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  address_space       = ["10.42.0.0/24"]
  tags                = local.tags
}

resource "azurerm_subnet" "runner" {
  name                            = "runner"
  virtual_network_name            = azurerm_virtual_network.this.name
  resource_group_name             = azurerm_resource_group.this.name
  address_prefixes                = ["10.42.0.0/24"]
  default_outbound_access_enabled = false
}

# No rules of our own: Azure's defaults deny everything from outside the network.
resource "azurerm_network_security_group" "runner" {
  name                = "${local.name}-runner"
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

resource "azurerm_subnet_network_security_group_association" "runner" {
  subnet_id                 = azurerm_subnet.runner.id
  network_security_group_id = azurerm_network_security_group.runner.id
}

resource "azurerm_public_ip" "runner" {
  name                = "${local.name}-egress"
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_network_interface" "runner" {
  name                = "${local.name}-runner"
  location            = local.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.runner.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.runner.id
  }
}

# A change of `custom_data` (owners, slots, runner release) replaces the machine.
resource "azurerm_linux_virtual_machine" "runner" {
  name                  = "${local.name}-runner"
  computer_name         = "${local.name}-runner"
  location              = local.location
  resource_group_name   = azurerm_resource_group.this.name
  size                  = var.vm_size
  priority              = "Spot"
  eviction_policy       = "Deallocate"
  max_bid_price         = -1
  admin_username        = "azureuser"
  network_interface_ids = [azurerm_network_interface.runner.id]
  custom_data           = base64encode("#cloud-config\n${yamlencode(local.cloud_config)}")
  disk_controller_type  = "NVMe"
  secure_boot_enabled   = true
  vtpm_enabled          = true
  tags                  = local.tags

  admin_ssh_key {
    username   = "azureuser"
    public_key = local.unused_public_key
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = 64
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = "latest"
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.runner.id]
  }

  # Managed storage: the serial console needs it.
  boot_diagnostics {}

  lifecycle {
    # A newer image is not a reason to throw the machine away.
    ignore_changes = [source_image_reference]
  }

  depends_on = [azurerm_role_assignment.runner_app_key, azurerm_subnet_network_security_group_association.runner]
}
