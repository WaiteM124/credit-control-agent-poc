# ADR-008: Load new secrets from Proton Pass

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

Miles's rule from 30 December 2026 is that any new API key or secret the project needs is stored in Proton Pass and loaded at runtime with `pass-cli`. Existing keys already in `.env` stay there.

## Decision

- New secrets are declared as `pass://<vault-identifier>/<item-identifier>/<field-name>` references in gitignored `.env.pass`. The committed template is `.env.pass.example`.
- `pass-cli run --env-file` injects the resolved values as process environment variables. Settings keep reading the process environment.
- A declared new secret that is missing, empty, or still a `pass://` reference fails with a clear error.
- Existing `LANGFUSE_*` and `LLM_API_KEY` values are not migrated.

## Alternatives

- Keep putting every new secret in `.env`. Rejected by the 30 December 2026 rule.
- Migrate existing keys to Proton Pass in the same change. Rejected: the rule leaves current keys where they are.

## Consequences

Local runs that need a new secret use `scripts/with-secrets.ps1` or `scripts/with-secrets.sh`. CI stays free of Proton Pass. See [docs/secrets.md](../secrets.md).
