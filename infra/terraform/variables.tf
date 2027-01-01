variable "project" {
  type        = string
  description = "Short project name used in resource names and tags."
}

variable "owner" {
  type        = string
  description = "Owner tag, for example a GitHub handle."
}

variable "environment" {
  type        = string
  description = "Deployment environment tag (for example staging or production)."
}

variable "location" {
  type        = string
  description = "Azure region. Defaults to UK South."
  default     = "uksouth"
}

variable "tenant_id" {
  type        = string
  description = "Entra ID tenant id. Use a placeholder in examples; never commit a real tenant id."
}

variable "domain" {
  type        = string
  description = "Public hostname for Langfuse, used for NEXTAUTH_URL and the Entra redirect URI."
}

variable "enable_private_cluster" {
  type        = bool
  description = "When true, AKS is private and API server public access is disabled."
  default     = true
}

variable "enable_private_endpoints" {
  type        = bool
  description = "When true, Postgres, Redis, Storage and Key Vault use private endpoints."
  default     = true
}

variable "retention_days" {
  type        = number
  description = "Langfuse project retention in days. Also used for Postgres backup retention."
  default     = 30
}

variable "aks_node_vm_size" {
  type        = string
  description = "AKS node VM size."
  default     = "Standard_D4s_v5"
}

variable "aks_node_count" {
  type        = number
  description = "AKS node count."
  default     = 2
}

variable "postgres_sku_name" {
  type        = string
  description = "PostgreSQL Flexible Server SKU."
  default     = "GP_Standard_D2ds_v5"
}

variable "budget_limit_gbp" {
  type        = number
  description = "Monthly consumption budget in pounds sterling."
  default     = 400
}

variable "budget_alert_email" {
  type        = string
  description = "Email that receives the budget alarm. Do not commit a personal address in examples."
}

variable "vnet_cidr" {
  type        = string
  description = "Virtual network address space."
  default     = "10.40.0.0/16"
}
