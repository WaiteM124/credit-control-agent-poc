# Architecture Decision Records

Lightweight ADRs for durable choices in this repository. Prefer reconstructing decisions from code and the README over inventing rationale.

## Format

Each record is `ADR-NNN-short-title.md`. Start new records from [ADR-000-template.md](ADR-000-template.md). Take the next free number, and rebase before adding one to avoid number clashes.

## Index

| ADR | Title | Status |
|---|---|---|
| [000](ADR-000-template.md) | ADR template | — |
| [001](ADR-001-use-ai-project-template.md) | Use the ai-project-template engineering standards | Accepted |
| [002](ADR-002-template-platform-defaults.md) | Platform defaults for security, observability, and delivery | Accepted |
| [003](ADR-003-langfuse-tracing-kit.md) | Separate Langfuse tracing kit with fail-safe export | Accepted |
| [004](ADR-004-fail-closed-invoice-approval.md) | Only deterministic checks may approve an invoice | Accepted |
| [005](ADR-005-offline-eval-gate.md) | Deterministic offline eval gate, with a labelled stand-in model | Accepted |
| [006](ADR-006-azure-private-langfuse.md) | Azure UK South platform for private Langfuse; remove the AWS skeleton | Accepted |
| [007](ADR-007-codeql-without-code-scanning.md) | Run CodeQL analysis when code scanning is not enabled | Accepted |
| [008](ADR-008-proton-pass-new-secrets.md) | Load new secrets from Proton Pass | Accepted |
| [009](ADR-009-provision-poc-dashboards.md) | Provision POC dashboards from a versioned definition | Accepted |
| [010](ADR-010-eval-confidence-intervals.md) | Report Wilson intervals and warn when they span the eval threshold | Accepted |
| [011](ADR-011-mask-before-model-default.md) | Mask model payloads by default | Accepted |
| [012](ADR-012-dev-holdout-split.md) | Gate on a locked holdout split | Accepted |
| [013](ADR-013-pin-dated-model-ids.md) | Pin dated model ids outside local | Accepted |
| [014](ADR-014-data-retention.md) | Set retention for traces and exports | Accepted |
| [015](ADR-015-acceptance-criteria.md) | Judge acceptance on the holdout with Wilson intervals | Accepted |
| [016](ADR-016-domain-adapter-split.md) | Separate the reusable core from the invoice example | Accepted |

When behaviour changes, update the relevant ADR (or supersede it) and keep `AGENTS.md` in sync.
