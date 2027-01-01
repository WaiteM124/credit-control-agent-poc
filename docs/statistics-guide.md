# Statistics guide for stakeholders

A plain-English guide to the statistics this kit uses. Aimed at non-statisticians who need to understand what the numbers mean and what claims they support.

---

## Why we use statistics at all

When an eval runs on a small test set, random chance can make a prompt look better or worse than it really is. Statistics tell us how much uncertainty the sample size creates. Without them, a "100% accuracy" claim on 7 cases is misleading: the true accuracy could easily be 65% and we got lucky.

This kit reports every accuracy figure with:

1. **The count (`n`)**: how many cases were scored.
2. **A confidence interval**: the range where the true accuracy probably sits.

---

## Accuracy with Wilson confidence interval

### What question does it answer?

"Given that I saw 45 correct out of 50 cases, what is the likely range for the true accuracy?"

### How to read it

An accuracy of **90.00% (95% Wilson interval 0.7845–0.9568, n=50)** means:

- The measured accuracy is 90%.
- We are 95% confident the true accuracy is between 78.45% and 95.68%.
- The sample had 50 cases.

A wider interval means more uncertainty (usually from fewer cases).

### Worked example from this repo

The stats module computes `wilson_interval(45, 50)`:

```
successes = 45
n = 50
rate = 45/50 = 0.90
```

The 95% Wilson interval is **0.7845–0.9568**.

Interpretation: "We observed 90% accuracy. With 50 cases, the true accuracy is probably between 78% and 96%."

### Where it appears in Langfuse

- **Dataset run scores**: Each published run includes scores like `cost_code_exact_wilson` (the point estimate), `cost_code_exact_n`, `cost_code_exact_ci_low`, and `cost_code_exact_ci_high`.
- **Score comments**: The comment field shows the interval in human-readable form, e.g. "95% Wilson 0.7845–0.9568; n=50".
- **Score metadata**: The `metadata` object includes `n`, `successes`, `ci_low`, `ci_high`, and `level` (0.95).

### Common pitfalls

| Pitfall | Why it matters |
|---------|----------------|
| Ignoring `n` | A 100% score on 3 cases means almost nothing. |
| Confusing interval with range of scores | The interval is about the *true* accuracy, not the spread of observed scores. |
| Claiming "significant improvement" without comparing intervals | Two runs can both score 90% yet have overlapping intervals, meaning the difference might be chance. |

---

## Sample-size planning

### What question does it answer?

"How many test cases do I need to detect a 5-point (or 3-point, or 2-point) difference with confidence?"

### How to read it

The table below shows the **minimum n** needed to get a 95% confidence interval no wider than ±X points when the true accuracy is around 90%:

| Desired precision | Minimum n |
|-------------------|----------:|
| ±5 points         |       139 |
| ±3 points         |       385 |
| ±2 points         |       865 |

If you want to claim "accuracy is 92% ± 3 points", you need roughly 385 cases.

### Worked example

```bash
make sample-size
```

Output:

```
Planning n for a 95% Wald half-width at p=0.9
margin_points  n
±5             139
±3             385
±2             865
```

The current synthetic holdout has only 7 cases, far below any row in this table. That's why the eval gate prints threshold warnings.

### Where it appears in Langfuse

Sample-size planning is a *before-you-run* calculation. It does not appear in Langfuse directly, but informs how large your dataset should be before you trust the results.

### Common pitfalls

| Pitfall | Why it matters |
|---------|----------------|
| Using the planning `n` as a measured result | These are targets, not outcomes. |
| Assuming the formula works at all accuracy levels | Near 50% accuracy, you need more cases; near 99%, fewer. |

---

## McNemar test: comparing two runs or prompts

### What question does it answer?

"Did prompt B actually perform better than prompt A, or is the difference just noise?"

### How to read it

The McNemar test looks at **discordant pairs**—cases where A and B gave different answers:

| Term | Meaning |
|------|---------|
| **Fixed** | Cases wrong in A but correct in B |
| **Broken** | Cases correct in A but wrong in B |
| **Both right** | Both got it correct |
| **Both wrong** | Both got it wrong |

If B fixed many cases and broke few, B is probably better. The **p-value** tells you how likely the observed difference is due to chance.

**Verdict meanings:**

| Verdict | What it means |
|---------|---------------|
| `better` | B is significantly better than A (p < 0.05) |
| `worse` | B is significantly worse than A (p < 0.05) |
| `not distinguishable at this sample size` | The difference could be chance |

### Worked example

Suppose you compare two prompt versions on 50 shared cases:

- Fixed (wrong→right): 8
- Broken (right→wrong): 2
- Both right: 35
- Both wrong: 5

```python
from evals.stats import mcnemar_exact_p, paired_verdict

fixed, broken = 8, 2
p = mcnemar_exact_p(fixed, broken)  # ≈ 0.109
verdict = paired_verdict(fixed, broken)  # "not distinguishable at this sample size"
```

Even though B fixed more than it broke, 10 discordant pairs isn't enough evidence. With 80 fixed and 20 broken, the verdict would be `better`.

### Where it appears in Langfuse

The comparison is offline (not stored in Langfuse). Run:

```bash
make compare RUN_A=evals/reports/prompt-v1.json RUN_B=evals/reports/prompt-v2.json
```

The output shows counts and verdicts for each metric. You could record the verdict in a Langfuse comment or metadata if you want an audit trail.

### Common pitfalls

| Pitfall | Why it matters |
|---------|----------------|
| Comparing on different case sets | Only shared cases count. The report shows how many were excluded. |
| Using many comparisons without correction | Running 20 comparisons at α=0.05 will give ~1 false positive by chance. |

---

## Subset metrics

### What question does they answer?

"What is the accuracy *on this subset* of cases—e.g. adversarial inputs, or the `edge` tag?"

### How to read it

Each subset has its own `n` (the number of cases in that subset). The Wilson interval is calculated using that subset's count, not the full dataset's.

Example output:

```
### `edge` (n=4)
| Metric           | Correct | n | Rate   | 95% Wilson interval |
|------------------|--------:|--:|-------:|---------------------|
| cost_code_exact  | 4       | 4 | 1.0000 | 0.5101-1.0000       |
```

A perfect 4/4 still has a wide interval (51%–100%) because `n` is small.

### Where it appears in Langfuse

Subset breakdowns appear in the eval Markdown report and acceptance report. Each Langfuse dataset item can have tags (e.g. `edge`, `injection`), and the eval groups results by tag.

### Common pitfalls

| Pitfall | Why it matters |
|---------|----------------|
| Claiming "100% on adversarial cases" without the interval | 4/4 could easily be 60% true accuracy. |
| Mixing subset `n` with overall `n` | Each subset uses its own count. |

---

## Acceptance gates: pass, fail, inconclusive

### What question does it answer?

"Based on the holdout results, should we promote this model to production?"

### How to read the verdicts

| Verdict | What happened |
|---------|---------------|
| **pass** | The sample is large enough (`n ≥ minimum_n`) and the entire Wilson interval sits at or above the threshold. |
| **fail** | The sample is large enough, the interval doesn't span the threshold, and the accuracy is below it. |
| **inconclusive** | Either `n < minimum_n` or the interval spans the threshold—we cannot tell if the threshold is met. |

**Inconclusive is not a pass.** It means "we don't have enough evidence either way."

### Worked example

Configuration in `config/acceptance.yaml`:

```yaml
criteria:
  - id: cost-code-exact
    metric: cost_code_exact
    threshold: 1.0
    minimum_n: 139
```

Suppose you run on the 7-case holdout and score 7/7 (100%). The Wilson interval is 0.6457–1.0000.

- The interval *spans* the threshold (1.0 is inside the interval).
- `n=7` is below the minimum (139).
- **Verdict: inconclusive.**

To get a **pass**, you would need a large enough sample where the *lower bound* of the interval is at or above the threshold.

### Where it appears in Langfuse

The acceptance report is written to `evals/reports/acceptance.json` and printed to stdout. If you publish to Langfuse, you could record the verdict in run metadata or a score comment.

### Common pitfalls

| Pitfall | Why it matters |
|---------|----------------|
| Treating "inconclusive" as "probably fine" | It literally means we cannot tell. |
| Ignoring the `minimum_n` | A tiny sample cannot support strong claims. |

---

## Hard gates vs statistical gates

### What question does it answer?

"Should this check fail immediately on any miss, or should it use statistical tolerance?"

### The difference

| Gate type | Behaviour |
|-----------|-----------|
| **Hard gate** | Fails if the point estimate is below the threshold, even if the Wilson interval would otherwise be inconclusive. |
| **Statistical gate** | Uses the Wilson interval; only fails when the interval clearly misses the threshold. |

A hard gate is for requirements where *any* failure is unacceptable (e.g. "never approve a negative invoice"). A statistical gate is for metrics where you expect some errors and want to check the overall rate.

### Configuration

In `config/acceptance.yaml`, set `hard_gate: true` on a criterion to make it a hard gate:

```yaml
criteria:
  - id: amount-validation
    metric: amount_validation_exact
    threshold: 1.0
    minimum_n: 1
    hard_gate: true  # any failure = gate fails
```

### Common pitfalls

| Pitfall | Why it matters |
|---------|----------------|
| Using a hard gate for inherently noisy metrics | Model confidence or rationale quality will have natural variance. |
| Using a statistical gate for security invariants | "Never auto-approve negative amounts" should be a hard gate. |

---

## Why a 100% threshold can never pass a statistical gate

### The core problem

Even a perfect observed score (e.g. 7/7 = 100%) has a Wilson interval whose lower bound is *below* 100%:

| n | Observed | Lower bound | Upper bound |
|--:|:--------:|------------:|------------:|
| 7 | 7/7 = 100% | 64.57% | 100% |
| 50 | 50/50 = 100% | 92.89% | 100% |
| 139 | 139/139 = 100% | 97.33% | 100% |

No finite sample can prove a true rate of 100%. There's always a chance the next case would fail.

### What to do instead

1. **Lower the threshold slightly.** A 99% threshold can be met with enough cases.
2. **Use a hard gate for binary invariants.** If the rule is "never approve negative amounts", that's a hard-coded check in the rules, not a statistical threshold on eval results.
3. **Increase the sample size.** At n=139, a 99% lower bound requires about 139/139 correct. At n=865, you might hit it with 1 error.

### Choosing an achievable threshold

Use this table to pick a threshold your sample size can support:

| Sample size | Approx. achievable lower-bound threshold (perfect score) |
|------------:|----------------------------------------------------------:|
| 7           | ~65%                                                      |
| 50          | ~93%                                                      |
| 139         | ~97%                                                      |
| 385         | ~99%                                                      |

If you need a 99% gate and have only 50 cases, either expand the dataset or accept that the gate will be inconclusive.

---

## Summary: where to find each statistic in Langfuse

| Statistic | Where in Langfuse |
|-----------|-------------------|
| **Wilson interval** | Dataset run scores: `{metric}_wilson`, `{metric}_ci_low`, `{metric}_ci_high`, `{metric}_n`. Comment shows full sentence: "{Label}: {successes}/{n} correct ({rate}%). 95% confidence interval: {ci_low}%-{ci_high}%. The true accuracy probably lies in this range." Metadata includes `n`, `successes`, `ci_low`, `ci_high`, `level`. |
| **Sample count** | Score metadata `n`; score names ending `_n`; comment text. |
| **Subset metrics** | Dataset run scores: `{metric}_subset_{tag}`, `{metric}_subset_{tag}_n`, `{metric}_subset_{tag}_ci_low`, `{metric}_subset_{tag}_ci_high`. Each tag gets its own scores. POC - Sign-off dashboard shows subset accuracy widget. |
| **Acceptance verdict** | Dataset run scores: `gate_overall`, `gate_{criterion}`, `gate_{criterion}_threshold`. POC - Sign-off dashboard shows gate widgets. |
| **McNemar comparison** | Dataset run scores (when `--compare-to` used): `compare_{metric}_verdict`, `compare_{metric}_p_value`, `compare_{metric}_fixed`, `compare_{metric}_broken`. POC - Sign-off dashboard shows comparison widget. |

---

## Glossary

| Term | One-line definition |
|------|---------------------|
| **Wilson interval** | A confidence interval for a proportion that works well even with small samples or extreme rates. |
| **n** | The number of cases scored. |
| **Confidence level** | How sure we are the interval contains the true value (usually 95%). |
| **McNemar test** | A statistical test comparing two paired measurements to see if one is better. |
| **Discordant pair** | A case where the two runs gave different answers. |
| **p-value** | The probability of seeing results this extreme if there's no real difference. Under 0.05 is usually "significant". |
| **Hard gate** | A pass/fail check that fails on any miss, ignoring statistical tolerance. |
| **Statistical gate** | A check that uses confidence intervals to allow some measurement noise. |
| **Threshold** | The minimum acceptable accuracy. |
| **Inconclusive** | The sample is too small or the interval spans the threshold—we cannot tell if the requirement is met. |
