# Dashboards, review queue and manual setup

`make langfuse-setup` creates score configs and the annotation queues through the public API. It then provisions the custom dashboards. `make dashboards` provisions the same dashboards on their own and can be re-run.

On Windows, without Make:

```powershell
$env:APP_ENV = "local"
$env:LANGFUSE_BASE_URL = "http://localhost:3000"
.\scripts\dashboards.ps1
```

The script reads Langfuse keys from the process environment or `.env`. If `.env.pass` exists, it runs through `scripts/with-secrets.ps1`. It does not print secrets.

## How provisioning works

Definitions live in `config/dashboards.v1.json`. The provisioner uses the same unstable Langfuse REST API that this kit already used for `Invoice quality cost speed errors`:

- `GET` and `POST /api/public/unstable/dashboard-widgets`
- `PATCH /api/public/unstable/dashboard-widgets/{widgetId}`
- `GET` and `POST /api/public/unstable/dashboards`
- `PATCH /api/public/unstable/dashboards/{dashboardId}`
- `POST /api/public/unstable/dashboards/{dashboardId}/placements`

Widgets and dashboards are matched by name. A re-run updates the existing classic widget and adds a placement only when that widget id is not already on the dashboard. Provisioning writes a `[poc:<domain>]` marker into descriptions and refuses to overwrite a dashboard or widget that lacks that marker. Use a dedicated Langfuse project for each POC.

Eval publish from a saved report reconstructs retrieval and generation observations when the report stored masked traces at eval time. A report without those traces still publishes scores.

Langfuse 4.107 in `events_only` mode does not serve `/api/public/traces`, dataset-run reads, or `/api/public/scores`. Dashboard provisioning does not call those endpoints. Observation reads elsewhere in the kit use `/api/public/v2/observations`.

These REST contracts can change. New widgets cannot use the legacy `traces` view. Classic widget create and update through REST do not accept multi-query or Markdown widgets. If a widget was later saved in the Langfuse UI, a classic update can return 409. In that case, edit the widget in the UI or delete it and run `make dashboards` again.

## Dashboards

### Invoice quality cost speed errors

The original overview: observation count, total cost, p95 latency, ERROR count, `cost_code_exact`, and `retrieval_top_score`.

### POC - Client overview

Audience: client managers.

| Widget | Source |
|---|---|
| Decision counts over time | Categorical score `decision` (`approve` or `review`), split by value |
| Human decision accuracy | Average boolean score `human_decision_correct` |
| Human cost-code accuracy | Average boolean score `human_cost_code_correct` |
| Generation cost | Sum of `totalCost` on `cost_code.suggest` and `cost_code.suggest_repeat` |
| Invoice count | Root observations named `invoice.process` |
| Review count by approval basis | Categorical score `approval_basis`, excluding `deterministic` |

Human accuracy tiles stay empty until reviewers write `human_decision_correct` and `human_cost_code_correct`. See [docs/annotation.md](annotation.md).

### POC - Engineering

Audience: the builder.

| Widget | Source |
|---|---|
| p95 latency by step | Observation `latency` p95, grouped by `name` |
| WARNING flags by step | Observations with `level` `WARNING`, grouped by `name` |
| Retrieval top score by day | Average `retrieval_top_score` on a time series |
| Confidence by prompt version | Average `model_confidence`, grouped by `observationPromptVersion` |
| Confidence by prompt label | Average `model_confidence`, grouped by `tags` |
| Decision and cost-code correctness | Average `decision_exact` and `cost_code_exact` from `make eval-publish` |

Run scores are attached to the `cost_code.suggest` observation so score widgets can read the generation prompt version. Each run is also tagged `prompt-version:<version>` and `prompt-label:<label>`, because Langfuse 4.107 has no prompt-label dimension.

### POC - Sign-off

Audience: non-technical client stakeholders for sign-off.

| Widget | Chart type | Source |
|---|---|---|
| Cost code accuracy | NUMBER | Average `cost_code_exact` |
| Decision accuracy | NUMBER | Average `decision_exact` |
| Retrieval accuracy | NUMBER | Average `retrieval_exact` |
| Accuracy with Wilson CI lower bound | PIVOT_TABLE | `<metric>` and `<metric>_ci` by metric |
| Overall gate verdict | HORIZONTAL_BAR | Categorical `gate_overall` (pass/fail/inconclusive) |
| Gate verdicts by criterion | PIVOT_TABLE | Categorical `gate_cost-code-exact`, `gate_decision-exact`, `gate_retrieval-exact`, `gate_decision-hard` |
| Subset accuracy by tag | HORIZONTAL_BAR | `subset_<tag>_<metric>` scores |
| Comparison verdicts | PIVOT_TABLE | Categorical `compare_<metric>` (better/worse/not distinguishable) |

The widgets use NUMBER, HORIZONTAL_BAR, and PIVOT_TABLE instead of LINE_TIME_SERIES to avoid plotting periods without evaluation runs as 0, which creates misleading spikes that look like accuracy dropping to zero.

Tiles fill after `make eval-publish` runs a full holdout. Widget descriptions link to [docs/eval-stats.md](eval-stats.md). See that guide for how to find plain-English CI summaries in Langfuse 4.107.

**Published scores from eval-publish:**

Per-item (on each dataset item):

- `<metric>` — binary 0 or 1 correctness
- `hard_gate` — optional flag for hard-gate criterion violations

Per-run (on the experiment run):

- `<metric>` — point accuracy (0–1)
- `<metric>_ci` — 95% Wilson CI lower bound (conservative estimate for go/no-go)

n, CI upper bound, successes are in score metadata. The dashboard reads point estimates; metadata carries the detail.

**Subset scores:**

- `subset_<tag>_<metric>` — accuracy on cases with this tag

n, CI bounds, successes are in score metadata.

**Gate verdict scores (holdout only):**

- `gate_overall` — categorical: pass, fail, or inconclusive
- `gate_<criterion-id>` — categorical verdict per criterion

Threshold, rate, n, CI bounds, hard_gate flag are in score metadata.

**Comparison scores (when `--compare-to` used):**

- `compare_<metric>` — categorical: better, worse, or not distinguishable

p-value, fixed, broken, both_right, both_wrong, n_paired are in score metadata.

## Limits of the REST widgets

- **Percent approve versus review.** The provisioned widget shows the two `decision` counts over time. A percentage needs a multi-query formula, which classic REST cannot create. In the UI, add a formula widget `(approve / total) * 100` if a percentage tile is required.
- **Cost per invoice.** Langfuse cost widgets report US dollars. The kit provisions total generation cost in USD and the invoice count. Cost per invoice is those two figures divided. Sterling in [docs/costs.md](costs.md) and generation metadata `cost_gbp` is a separate conversion, not the dashboard unit. Label any client figure as USD unless it has been converted.
- **WARNING type.** `statusMessage` is not a widget dimension on 4.107. WARNING tiles group by observation name, which is the step that raised the flag.
- **Prompt label.** There is no `promptLabel` or `observationPromptLabel` dimension. Label splits use tags. Those charts also show the document-type and environment tags already on the trace.
- **Eval correctness by prompt version.** `decision_exact` and `cost_code_exact` are written by experiment evaluators onto the experiment task observation, which has no prompt version. The engineering dashboard therefore splits those scores by tags. The `observationPromptVersion` tile fills only if those scores later carry a prompt version.
- **Live cost-code correctness.** The invoice pipeline does not emit `cost_code_exact`. That score needs a labelled expected code, which live runs do not have. Use `human_cost_code_correct` after review, or `cost_code_exact` after `make eval-publish`.

## Manual dashboard steps

Use these only if the API rejects a payload. Confirm the controls on the instance you are using.

1. Sign in to Langfuse and open the project.
2. Go to **Dashboards** and create `Invoice quality cost speed errors`, `POC - Client overview`, `POC - Engineering`, and `POC - Sign-off`.
3. Add classic widgets on the **Observations** or **Scores** views. Do not use the legacy **Traces** view.
4. For cost, sum **Total cost** and label the tile USD.
5. For latency, use observation duration and p95, grouped by observation name on the engineering dashboard.
6. For errors and warnings, filter `level` to `ERROR` or `WARNING`.
7. Add score widgets for the names in the tables above.
8. For Sign-off, use `<metric>`, `<metric>_ci`, `subset_<tag>_<metric>`, `compare_<metric>` and `gate_*` scores from eval-publish. See [docs/eval-stats.md](eval-stats.md).
9. Save each dashboard.

Home, Cost, Latency and Usage dashboards already exist as Langfuse-managed views.

## Review queue

1. `make langfuse-setup` creates score configs `review-decision`, `rationale-quality`, `retrieval_top_score`, `retrieval_relevant`, `policy_checks_passed`, `model_confidence`, `decision`, `approval_basis`, `human_decision_correct`, `human_cost_code_correct`, `human_review_note_quality`, and gate verdict configs `gate_overall`, `gate_cost-code-exact`, `gate_decision-exact`, `gate_retrieval-exact`, `gate_decision-hard`. Thresholds are in score metadata.
2. The same command creates annotation queues `invoice-human-review` and `Invoice review - weekly sample`. Weekly sampling and judge agreement are in [docs/annotation.md](annotation.md).
3. Routed invoices are appended to `var/review_queue.jsonl` and, when a trace id exists, added to the Langfuse queue.
4. After a person reviews a case, add it to the dataset:

```bash
python -m app.review add-to-dataset --invoice-id INV-1002 --cost-code 6100 --decision review
```
