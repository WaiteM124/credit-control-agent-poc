# ADR-011: Mask model payloads by default

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

Traces were always masked, but `MASK_BEFORE_MODEL` defaulted to off. Invoice text, including personal or bank fields, could reach the model provider.

## Decision

`MASK_BEFORE_MODEL` defaults to on. Setting it to `false` is an explicit opt-out. The process logs a warning when the opt-out is used. Traces remain masked either way.

## Alternatives

- Keep the previous default for a local synthetic demo. That leaves the unsafe path as the default.
- Remove the opt-out. Some local debugging still needs the unmasked payload, so the opt-out stays and is logged.

## Consequences

- A default run sends masked fields to the provider.
- Coding quality on a real model may drop when clues are redacted. That trade-off is documented in `docs/masking.md`.
