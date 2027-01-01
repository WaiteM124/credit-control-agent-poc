# Azure Terraform for private Langfuse

This directory provisions the Azure platform for a private, client-hosted Langfuse instance. **Validate only in this repository.** Do not apply unless Miles has asked for a real deployment.

The unused AWS skeleton from the project template was removed. This kit is for UK finance POCs that need data to stay in a client's Azure tenant, with Entra ID sign-in. AWS was not part of that requirement.

## What it contains

- UK South by default (`location = uksouth`).
- Virtual network and subnets, with optional private AKS and private endpoints for Key Vault, Redis and blob storage. PostgreSQL uses VNet injection when private endpoints are enabled.
- User-assigned managed identity and workload identity federation.
- Key Vault with RBAC, holding the Postgres password and Entra client secret.
- PostgreSQL Flexible Server, Azure Cache for Redis, and a private blob container.
- Entra ID application for Langfuse SSO (`AUTH_AZURE_AD_*`, redirect `/api/auth/callback/azure-ad`).
- Retention days for Postgres backups and, after Helm install, `LANGFUSE_INIT_PROJECT_RETENTION`.
- A resource-group consumption budget in pounds sterling.

ClickHouse still runs in AKS through the Langfuse Helm chart. That chart install is documented, not applied here.

## Validate

```bash
cd infra/terraform
terraform init -backend=false
terraform fmt -check
terraform validate
```

## Before any future apply

1. Replace backend placeholders. `terraform init` with the Azure backend will fail until those names are real.
2. Pass `tenant_id`, `domain` and `budget_alert_email` from an uncommitted tfvars file.
3. Never commit secrets, real tenant ids, or subscription ids.
4. After apply, install Langfuse with Helm and set:
   - `AUTH_AZURE_AD_CLIENT_ID`
   - `AUTH_AZURE_AD_CLIENT_SECRET` (the secret **value**)
   - `AUTH_AZURE_AD_TENANT_ID`
   - `AUTH_DISABLE_USERNAME_PASSWORD=true` once SSO is proven
   - `NEXTAUTH_URL=https://<domain>`
   - `LANGFUSE_INIT_PROJECT_RETENTION=<retention_days>`

Langfuse identifies users by email, so the Entra app must emit the `email` claim.
