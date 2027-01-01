# ADR-005: Deterministic offline eval gate, with a labelled stand-in model

**Status:** Accepted
**Date:** 2026-12-29

---

## Context

Pull requests need a quality gate that fails on regression and does not need API keys. A real model is not deterministic and would spend money on every push.

## Decision

CI runs the credit control workflow with `offline-deterministic-credit-control-agent` on the locked holdout. Exact scorers cover next action, tool calls, tool order, arguments, safety gate and escalation correctness. The committed baseline is the measured offline holdout score, with `n` and Wilson intervals. Development cases are for inspection and tuning only. A separate process proves that a deliberately worsened decision function fails the gate. Offline scores are never reported as real model quality. An AI judge is reserved for softer qualities and is compared with human ratings when used.

## Alternatives

- Run a live model in CI. That needs keys, costs money, and is not deterministic.
- Keep the template's identity eval. That would not test this workflow.

## Consequences

- The gate catches routing and retrieval regressions.
- It does not measure real model quality. Live evals stay manual.
