# ADR-009: Provision POC dashboards from a versioned definition

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

The kit already created one custom dashboard, `Invoice quality cost speed errors`, through Langfuse unstable REST endpoints. Each proof of concept also needs a client overview and an engineering view. Those dashboards must work on self-hosted Langfuse 4.107 in `events_only` mode, where `/api/public/traces` and `/api/public/scores` return 404.

## Decision

- Keep the existing unstable classic-widget API: list, create, and patch widgets and dashboards by name, then place widgets that are not already on the dashboard.
- Store the widget queries in `config/dashboards.v1.json`.
- Provision with `make dashboards` or `scripts/dashboards.ps1`. `make langfuse-setup` calls the same provisioner.
- Use only score, observation, and tag names the kit emits. Attach run scores to `cost_code.suggest` and tag traces with prompt version and label so engineering widgets can split those scores.
- Document REST limits: no formula widgets, cost in USD, no prompt-label dimension, and WARNING grouped by observation name.

## Alternatives

- Build multi-query percentage and cost-per-invoice widgets in the UI only. Rejected as the sole path: the kit should provision what the API can create, and document the formula tiles.
- Switch to `/api/public/v2/observations` for dashboard writes. Rejected: that endpoint reads observations. Dashboard writes remain on the unstable dashboard API that already worked on 4.107.
- Invent new live correctness scores. Rejected: live runs have no expected cost code. Human review and eval publish already emit the correctness scores.

## Consequences

A re-run updates dashboards by name and does not duplicate placements. Formula tiles for percentages and cost per invoice stay a documented UI step. Cost tiles are labelled USD. See [docs/dashboards.md](../dashboards.md).
