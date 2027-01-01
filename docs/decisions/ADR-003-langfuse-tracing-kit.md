# ADR-003: Separate Langfuse tracing kit with fail-safe export

**Status:** Accepted
**Date:** 2026-12-29

---

## Context

Each finance proof of concept needs the same observability: one trace per request, nested steps, masking, and no hard dependency on Langfuse being up. Putting that code inside the invoice sample would make the next POC copy workflow details by accident.

## Decision

Tracing lives in `src/app/tracing/`. The invoice sample calls it. Langfuse Python SDK 5.4.0 is pinned. Missing keys, a down host, or an SDK error disable export and leave the application running. Masking runs before export.

## Alternatives

- Instrument only with the `@observe` decorator. That is shorter, but it hides observation types and makes masking easier to skip.
- Require Langfuse for local runs. That would make CI and offline demos depend on a running stack.

## Consequences

- A new POC can keep the tracing package and replace the workflow.
- Traces may be missing when Langfuse is unconfigured. That is accepted.
- Masking is best-effort. See `docs/masking.md`.
