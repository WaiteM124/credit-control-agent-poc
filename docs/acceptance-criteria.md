# Acceptance criteria

Record the acceptance contract before tuning. The machine-readable copy is `config/acceptance.yaml`. The invoice file is a synthetic fixture. It is not a client-signed gold set and it is not a client acceptance claim.

## What each criterion records

| Field | Meaning |
|---|---|
| `metric` | Proportion metric name from `config/domain.yaml` |
| `threshold` | Rate the holdout must meet |
| `minimum_n` | Smallest holdout `n` that can support the claim |
| `holdout` | Locked split used for the judgement |
| `stop_rule` | What happens when a criterion fails or is inconclusive |

The current fixture uses `minimum_n: 139`. That is the planning `n` for a ±5 point half-width at p=0.9 in [eval-stats.md](eval-stats.md). It is not a measured eval result.

## How `make acceptance` judges

```bash
make acceptance
```

The command scores the locked holdout, then compares each criterion with the measured rate, `n` and 95% Wilson interval. `make acceptance ARGS='--report evals/reports/model-holdout.json'` judges a saved holdout report instead of re-running the offline model. Subset metrics use their own `n`. A criterion may set `hard_gate: true` so a miss fails even when the Wilson interval would otherwise be inconclusive. The report also includes a review confusion summary, auto-routing accuracy among auto-routed cases, and per-tag metric breakdowns with Wilson intervals.

| Verdict | Meaning |
|---|---|
| `pass` | `n` is at least the minimum and the Wilson interval sits at or above the threshold |
| `fail` | `n` is large enough, the interval does not span the threshold, and the interval sits below the threshold |
| `inconclusive` | `n` is below the minimum, or the Wilson interval spans the threshold |

The overall verdict is `fail` if any criterion fails, otherwise `inconclusive` if any criterion is inconclusive, otherwise `pass`. An inconclusive result is not a pass.

Exit codes: `0` pass, `2` inconclusive, `1` fail. CI runs `make acceptance`. On the current synthetic holdout, `n` is 7, which is below 139, so the honest result is inconclusive. CI prints that inconclusive is not a pass and does not treat exit `2` as a silent pass.

The report is written to `evals/reports/acceptance.json`. That file is gitignored and is covered by [data-retention.md](data-retention.md).

## Before a client readout

1. Agree the metric, threshold, minimum `n`, holdout and stop rule with the client.
2. Write those values into `config/acceptance.yaml`.
3. Keep tuning on the development split only.
4. Run `make acceptance` on the locked holdout.
5. Do not quote a pass unless the command returned `pass` on measured holdout results.
