variable "name" {
  description = "Prefix of every resource name. Server and vault names are global on Azure, so it also has to be free there."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,13}$", var.name))
    error_message = "Use 3 to 14 lowercase letters, digits or dashes: vault names stop at 24 characters."
  }
}

variable "location" {
  description = "Azure region."
  type        = string
  default     = "swedencentral"
}

variable "tags" {
  description = "Tags on every resource."
  type        = map(string)
  default     = {}
}

variable "plan_sku" {
  description = "App Service plan size. The platform keeps about 1.1 GB of it: B2 leaves 2.4 GB to the apps, B3 5.9 GB."
  type        = string
}

variable "plan_workers" {
  description = "Instances of the plan. Every app runs on each of them, so an app with an unguarded in-process timer must be fixed first."
  type        = number
  default     = 1
}

variable "postgres_sku" {
  description = "PostgreSQL compute. B_Standard_B1ms is 1 vCPU and 2 GB, B_Standard_B2s 2 vCPU and 4 GB."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "postgres_storage_mb" {
  description = "PostgreSQL storage. It grows by itself and never shrinks."
  type        = number
  default     = 32768
}

variable "postgres_max_connections" {
  description = "max_connections of the server, 15 of them reserved by Azure. Each role gets its own CONNECTION LIMIT, and their sum must stay under this."
  type        = number
  default     = 100
}

variable "postgres_extensions" {
  description = "Extensions a database may create."
  type        = list(string)
  default     = ["pg_trgm"]
}

variable "postgres_backup_days" {
  description = "Days of point-in-time recovery. Up to the server's own size it costs nothing."
  type        = number
  default     = 14
}

variable "address_space" {
  description = "A /22 for the network. Two platforms that will ever be peered need different ones."
  type        = string
  default     = "10.60.0.0/22"
}

variable "log_daily_cap_gb" {
  description = "Hard daily cap of the log workspace. 0.16 GB a day stays inside the 5 free GB a month."
  type        = number
  default     = 0.16
}

variable "alert_emails" {
  description = "Who receives the alerts, name to address. Passed from outside the repository."
  type        = map(string)
}

variable "vault_admins" {
  description = "Object ids of the people who may read and write the platform vault, name to id."
  type        = map(string)
}

variable "ops_image" {
  description = "Image of the maintenance shell (infra/azure/ops), by digest. Null leaves the shell out, which is right until the registry holds it."
  type        = string
  default     = null
}

variable "registry_id" {
  description = "Container registry the maintenance shell is pulled from."
  type        = string
  default     = null
}
