# ADR-015: Judge acceptance on the holdout with Wilson intervals

**Status:** Accepted
**Date:** 2026-12-30

---

## Context

The kit had no signed threshold, sample size or stop rule tied to a measured eval.

## Decision

Record each criterion in `config/acceptance.yaml`: metric, threshold, minimum `n`, holdout and stop rule. `make acceptance` scores the holdout and returns pass, fail or inconclusive. Inconclusive means `n` is below the minimum or the Wilson interval spans the threshold. The synthetic fixture uses minimum `n` 139, the ±5 point planning figure at p=0.9. That command is not part of the required CI gate.

## Alternatives

- Pass on the point estimate alone. That overstates a small holdout.
- Fail CI when the synthetic fixture is inconclusive. That would fail an honest small sample.

## Consequences

- The current synthetic holdout is inconclusive, because `n` is 7.
- A client readout still needs a signed contract and a holdout large enough for the claim.
