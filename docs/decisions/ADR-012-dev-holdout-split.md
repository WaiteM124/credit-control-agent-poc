# ADR-012: Gate on a locked holdout split

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

The same synthetic cases were used to inspect failures and to judge the eval gate. Prompt edits could overfit the reported score.

## Decision

Split the dataset into `evals/datasets/dev/` and `evals/datasets/holdout/`. The split is deterministic and stratified by expected decision: within each decision, sort by id, and hold out a case when its index modulo 3 is 0. The gate, prove, publish and acceptance commands read the holdout. Inspection and tuning commands read the development split and set `AP_EVAL_FORBID_HOLDOUT=1`. The baseline records the measured holdout scores and Wilson intervals. The synthetic cases remain a regression fixture, not client gold.

## Alternatives

- Keep one combined file and rely on discipline. That does not stop a tuning command from reading the gate cases.
- Random split. A random split is harder to reproduce and can unbalance a small set.

## Consequences

- The holdout is small. A perfect score still has a wide Wilson interval.
- Reviewed cases are appended to the development split only.
