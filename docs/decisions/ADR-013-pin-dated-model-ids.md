# ADR-013: Pin dated model ids outside local

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

Staging and production used the alias `gpt-4o-mini`. That alias can move, so a later run is not the same system.

## Decision

Pin staging and production chat and judge ids to `gpt-4o-mini-2024-07-18`, the dated snapshot listed by OpenAI and Azure for that model. OpenAI marks the snapshot deprecated. Validation rejects bare aliases and undated ids outside local. Each generation records `model_id` and `model_version`. Azure calls still use `AZURE_OPENAI_DEPLOYMENT`; a bare alias deployment is rejected in staging and production.

## Alternatives

- Leave the alias and record whatever the provider returns. That does not pin the configured system.
- Invent a newer snapshot that the provider pages used here do not list. That would fabricate a model id.

## Consequences

- A later provider retirement of the dated snapshot needs an explicit config change.
- Local offline and local CPU ids stay undated because they are not moving provider aliases.
