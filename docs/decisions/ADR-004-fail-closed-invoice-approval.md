# ADR-004: Only deterministic checks may approve an invoice

**Status:** Accepted
**Date:** 2026-12-29

---

## Context

The sample suggests a cost code with a model. A model can be wrong, injected, or unavailable. Finance reviewers need a clear rule for when the system may approve without a person.

## Decision

The model may suggest a cost code and a confidence score. Self-reported confidence may only lower trust: a score below `CONFIDENCE_THRESHOLD` routes to review, and a high score is not sufficient to approve. Approval happens only when every deterministic check passes: totals, currency, retrieval present and relevant, fresh and unconflicted policies, auto-approve retrieval score and margin, specific description, model success, cost code present in a live retrieved policy and equal to the top hit, consistent rationale, optional self-consistency, amount limit, and no instruction-like text. Any failure routes to human review.

## Alternatives

- Let a high-confidence model approve on its own. That would make a wrong or injected suggestion sufficient.
- Always send every invoice to a person. That would hide whether the checks work.

## Consequences

- False approvals are harder. Some valid invoices will wait for a person.
- The debug trace shows which check failed.
