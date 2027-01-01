output "resource_group_name" {
  description = "Resource group that holds the Langfuse Azure stack."
  value       = azurerm_resource_group.this.name
}

output "aks_name" {
  description = "AKS cluster name."
  value       = azurerm_kubernetes_cluster.this.name
}

output "key_vault_uri" {
  description = "Key Vault URI. Secret values are not output."
  value       = azurerm_key_vault.this.vault_uri
}

output "postgres_fqdn" {
  description = "PostgreSQL Flexible Server FQDN."
  value       = azurerm_postgresql_flexible_server.this.fqdn
}

output "entra_client_id" {
  description = "Entra application client id for AUTH_AZURE_AD_CLIENT_ID."
  value       = azuread_application.langfuse.client_id
}

output "managed_identity_client_id" {
  description = "User-assigned managed identity client id for workload identity."
  value       = azurerm_user_assigned_identity.langfuse.client_id
}

output "retention_days" {
  description = "Configured Langfuse and Postgres retention in days."
  value       = var.retention_days
}

output "helm_notes" {
  description = "Application install is a separate Helm step after apply. This repository only validates Terraform."
  value       = "Install the Langfuse Helm chart into namespace langfuse, set AUTH_AZURE_AD_* from Key Vault, and set LANGFUSE_INIT_PROJECT_RETENTION to var.retention_days."
}
