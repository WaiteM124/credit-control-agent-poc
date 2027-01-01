# ADR-010: Report Wilson intervals and warn when they span the eval threshold

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

The offline eval gate compares point estimates with a committed baseline. The synthetic set has 21 cases. A point estimate of 1.0 on that set is compatible with a true rate well below 1.0. Client comparisons of two runs also need a paired test, because the cases are the same items.

## Decision

Every proportion metric reports `n` and a 95% Wilson interval in the eval JSON, the Markdown report, the CI eval-gate log, and Langfuse run scores.

The gate continues to fail on the point estimate. It warns, and does not fail, when the Wilson interval spans the baseline threshold. Failing on the lower bound would reject a perfect 21/21 run, whose lower bound is below 1.0.

Two runs on the same cases are compared with fixed, broken, both-right and both-wrong counts and a two-sided exact McNemar test. The verdict is `better`, `worse`, or `not distinguishable at this sample size`.

## Alternatives

- Fail the gate when the lower bound is below the baseline. That is stricter than the current sample can support.
- Report only the point estimate. That overstates what 21 cases show.
- Use an unpaired test for two runs. The cases are paired, so McNemar is the matching test.

## Consequences

- A passing gate can still print a threshold warning.
- A larger labelled set is required before a ±5 point claim at p=0.9. The planning table is in `docs/eval-stats.md`.
