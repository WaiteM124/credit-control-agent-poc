# Eval statistics

Proportion metrics are reported with the sample size and a 95% Wilson score interval. A point estimate alone hides how little a small holdout can say.

The statistical functions are provided by [setec-evals](https://github.com/WaiteM124/setec-evals), a reusable package for acceptance testing and sign-off of AI POCs. For detailed documentation on the statistics, see the setec-evals README.

## Where the interval appears

- `make eval` prints JSON and a Markdown table, and writes `evals/reports/latest.json` and `evals/reports/latest.md`. Those files are gitignored.
- The CI eval gate runs `make eval`, so the same interval and `n` appear in the job log.
- `make eval-compare` includes a `proportions` block for each prompt version.
- `make eval-judge` reports `agreement_interval` for binary judge-human agreement.
- `make eval-publish` writes run-level Langfuse scores named `<metric>_n`, `<metric>_ci_low`, `<metric>_ci_high`, and `<metric>_wilson`. The Wilson score comment and metadata carry `n` and the bounds. On self-hosted Langfuse 4.107 in `events_only` mode, read them with `GET /api/public/experiments?fromStartTime=...&fields=core,metadata,scores` and `GET /api/public/v3/scores?fields=core,details,subject,annotation`. `GET /api/public/scores` and dataset-run routes return 404 on that mode.
- The **POC - Sign-off** dashboard shows accuracy with CI bounds, gate verdicts, and sample sizes. Create it with `make dashboards`.

Covered proportions: `cost_code_exact`, `decision_exact`, `retrieval_exact`, and judge agreement.

## Finding statistics in Langfuse 4.107

The plain-English summaries appear in several places in Langfuse 4.107:

1. **Experiment description** — after `make eval-publish`, open **Experiments** in the left sidebar, click the experiment run, and read the description at the top. It contains a plain-English summary like:

   > Suggested cost code matched the expected code: 7/7 correct (100.0%). 95% confidence interval: 64.6%-100.0%. The true accuracy probably lies in this range.

2. **Run-level scores** — in the same experiment view, scroll to the **Scores** section. Each `<metric>_wilson` score has a comment with the same plain-English summary. Click a score row to see its full comment and metadata.

3. **POC - Sign-off dashboard** — open **Dashboards** in the left sidebar and select **POC - Sign-off**. This dashboard shows accuracy trends, CI bounds, gate verdicts, and sample sizes in a non-technical sign-off format. Widget descriptions link back to this guide.

4. **API** — query `GET /api/public/experiments?fromStartTime=...&fields=core,metadata,scores` to retrieve the experiment metadata including the `plain_summary` field, or `GET /api/public/v3/scores?fields=core,details,subject,annotation` for individual score comments.

## Published score comment format

Each `<metric>_wilson` score comment uses a full-sentence format:

```
<Metric label>: <successes>/<n> correct (<rate>%).
95% confidence interval: <ci_low>%-<ci_high>%.
The true accuracy probably lies in this range.
```

Example:

> Suggested cost code matched the expected code: 7/7 correct (100.0%). 95% confidence interval: 64.6%-100.0%. The true accuracy probably lies in this range.

The metric labels are:
- `cost_code_exact` → "Suggested cost code matched the expected code"
- `decision_exact` → "Routing decision matched the expected decision"
- `retrieval_exact` → "Retrieved policies matched the expected policies"

## Eval gate

The gate reads only the locked holdout and still fails when a point estimate falls below `evals/baseline.json`. It does not fail because the Wilson lower bound is below the baseline. On the current 7-case holdout, a perfect 7/7 score has a 95% Wilson interval of 0.6457-1.0000, so a lower-bound gate would reject a clean offline run. `make eval-dev` scores the development split for inspection and does not apply the holdout baseline.

When the interval spans the baseline threshold, `make eval` prints a threshold warning and still passes if the point estimate meets the baseline. The warning means the sample cannot show that the true rate is at or above the threshold.

## Paired comparison

### Offline comparison (without publishing)

```bash
make eval
make compare RUN_A=evals/reports/latest.json RUN_B=2
```

`RUN_A` and `RUN_B` are report paths or prompt version numbers. On Windows:

```powershell
.\scripts\compare.ps1 -RunA evals\reports\latest.json -RunB 2
```

For each metric the report counts fixed, broken, both-right and both-wrong cases, then gives a two-sided exact McNemar p-value. The verdict for run B relative to run A is `better`, `worse`, or `not distinguishable at this sample size`. The test uses alpha 0.05. With no discordant pairs the p-value is 1 and the verdict is not distinguishable.

### Publishing comparison to Langfuse

To publish comparison scores alongside your eval results:

```bash
make eval-publish COMPARE_TO=evals/reports/baseline.json
```

This publishes the following scores for each metric:
- `compare_{metric}_verdict`: categorical verdict (better/worse/not distinguishable)
- `compare_{metric}_p_value`: McNemar two-sided exact p-value
- `compare_{metric}_fixed`: cases wrong in baseline but correct now
- `compare_{metric}_broken`: cases correct in baseline but wrong now

The POC - Sign-off dashboard includes a **Sign-off comparison verdicts** widget showing these verdicts. A typical workflow:

1. Run baseline eval and save the report: `make eval --split holdout && cp evals/reports/latest.json evals/reports/baseline.json`
2. Make changes to the prompt or model
3. Publish with comparison: `make eval-publish COMPARE_TO=evals/reports/baseline.json`

## Sample size

`make sample-size` prints the smallest `n` whose 95% Wald half-width is at most the stated margin when the proportion is 0.9:

| Half-width | n at p=0.9 |
|---|---:|
| ±5 points | 139 |
| ±3 points | 385 |
| ±2 points | 865 |

These are planning figures from `n = ceil(z^2 * p * (1-p) / margin^2)` with `z = 1.96`. They are not measured eval results, and they are not Wilson intervals. The current synthetic holdout has 7 cases, below every row in the table. The synthetic cases are a regression fixture, not client gold.

## Subset metrics

When publishing, `make eval-publish` writes per-tag subset scores for each configured edge tag (from `config/domain.yaml`):

- `{metric}_subset_{tag}`: accuracy rate on cases with this tag
- `{metric}_subset_{tag}_n`: sample count for this tag
- `{metric}_subset_{tag}_ci_low`: Wilson CI lower bound
- `{metric}_subset_{tag}_ci_high`: Wilson CI upper bound

For example, if you have cases tagged `edge` and `adversarial`, you get scores like:
- `cost_code_exact_subset_edge` (accuracy on edge cases)
- `cost_code_exact_subset_adversarial` (accuracy on adversarial cases)

The POC - Sign-off dashboard includes a **Sign-off subset accuracy by tag** widget showing these scores. Each tag has its own `n`, so a 100% score on 2 adversarial cases has much more uncertainty than 95% on 50 normal cases.

## Acceptance gate verdicts

When publishing a full holdout run, `make eval-publish` also writes acceptance gate verdict scores:

- `gate_overall` — categorical score with value `pass`, `fail`, or `inconclusive`
- `gate_<criterion-id>` — categorical verdict for each criterion in `config/acceptance.yaml`
- `gate_<criterion-id>_threshold` — numeric threshold for that criterion

Gate verdicts appear in the **POC - Sign-off** dashboard and can be queried via the scores API. A `pass` means the Wilson interval sits entirely at or above the threshold. `inconclusive` means the sample size is too small to judge (the interval spans the threshold). `fail` means the point estimate or interval is below the threshold.

## POC - Sign-off dashboard

The **POC - Sign-off** dashboard is designed for non-technical client sign-off. Create or update it with:

```bash
make dashboards
```

The dashboard shows (9 widgets):
- **Accuracy numbers** for cost code, decision, and retrieval metrics (NUMBER tiles)
- **Accuracy with 95% CI** pivot table showing all metrics with their CI bounds
- **Overall and per-criterion gate verdicts** (pass/fail/inconclusive)
- **Sample size (n)** as a number tile
- **Subset accuracy by tag** showing accuracy on edge/adversarial cases
- **Comparison verdicts** showing McNemar results vs baseline (requires `--compare-to`)

Widget descriptions link back to this guide. Open it in Langfuse under **Dashboards** → **POC - Sign-off**.
