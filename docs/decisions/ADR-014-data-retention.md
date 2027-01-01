# ADR-014: Set retention for traces and exports

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

Azure Terraform had a retention variable, but local Langfuse, annotation exports and eval reports had no stated retention or deletion path.

## Decision

Record retention per environment in `config/retention.yaml`. Default local Compose `LANGFUSE_INIT_PROJECT_RETENTION` to 30 days. Keep Azure `retention_days` at 30 and document the Helm setting. Add `make purge-exports` and `scripts/purge-exports.ps1` to delete export files older than the configured period. Document the stores in `docs/data-retention.md`.

## Alternatives

- Rely on operators to delete files by hand. That leaves no repeatable path.
- Claim that self-hosted Langfuse always deletes after 30 days. Langfuse documents automatic project retention as an Enterprise feature, so the docs state that limit.

## Consequences

- Export deletion is a local file operation. It does not delete Langfuse traces.
- Without Enterprise, operators still need ClickHouse TTLs or an equivalent expiry path.
