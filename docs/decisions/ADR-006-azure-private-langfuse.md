# ADR-006: Azure UK South platform for private Langfuse; remove the AWS skeleton

**Status:** Accepted
**Date:** 2026-12-29

---

## Context

The template shipped an optional AWS Terraform skeleton. This kit is for finance proofs of concept that need Langfuse in a client's Azure tenant, with Entra ID sign-in, Key Vault, managed identity, private networking and retention. The AWS files did not serve that requirement.

## Decision

Remove the AWS skeleton. Add Azure Terraform under `infra/terraform/` with UK South as the default. Validate only. Do not apply from this repository unless Miles asks. Local development uses the official Langfuse Docker Compose stack, pinned to Langfuse 4.107.0.

## Alternatives

- Keep the AWS skeleton unused. That would leave a misleading default.
- Wrap the official `langfuse-terraform-azure` module as-is. That module defaults to West Europe and expects a public domain plus Helm providers. This kit needs UK South, Entra ID and private options as first-class variables.

## Consequences

- Azure is the documented cloud path.
- Helm install of Langfuse remains a later step after any future apply.
- Terraform CI still runs `fmt` and `validate` when `infra/**` changes.
