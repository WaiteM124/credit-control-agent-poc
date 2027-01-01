# ADR-016: Separate the reusable core from the invoice example

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

Eval, publish, compare, annotation, review and dashboards called invoice functions and invoice names. A second POC had to edit those commands by hand.

## Decision

Add a domain-adapter interface that loads cases, runs one case, returns predicted fields, and declares metric names, observation names, prompt name and dataset name. The invoice package is the first adapter. `config/domain.yaml` holds metric names, dashboard path, queue names, root observation name and human score names. `make new-poc` scaffolds a new domain without copying invoice checks. The invoice example stays as the worked sample.

## Alternatives

- Document a fork-and-edit path only. That leaves the boundary unenforced.
- Rewrite the invoice workflow into a generic engine. That is larger than the kit needs for a second POC.

## Consequences

- A new domain must implement `run_case` before scoring. The scaffold refuses to invent predictions.
- The local review payload and the example judge prompt remain invoice-shaped until a new POC replaces them.
