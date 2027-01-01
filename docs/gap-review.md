# Gap review: client AI POC kit

Review of `WaiteM124/langfuse-poc-starter` on 30 December 2026, against the practice needed to run a client AI proof of concept with evals, tracing and delivery. The original audit did not implement the gaps. The six kit-side Must gaps listed under Done were implemented after that review.

The sample is a synthetic credit control workflow on self-hosted Langfuse 4.107. Offline scores from `offline-deterministic-credit-control-agent` are not real model quality.

## Already covered

- Synthetic JSONL cases with ids, expected cost code, decision and policy ids, tags, source and licence. The gate reads the locked holdout and fails on a point-estimate regression. `make eval-prove` shows a worsened decision function fails.
- Proportion metrics now report `n` and a 95% Wilson interval, and two runs on the same cases can be compared with an exact McNemar test. See `docs/eval-stats.md`.
- Prompt versions can be run side by side. Prompts are versioned files, with a local fallback, and traces tag prompt version and label.
- Model ids, temperature and max tokens live in `config/models.yaml`. Temperature is 0.0.
- A labelled offline judge can be compared with six synthetic human ratings. `docs/annotation.md` defines human score configs, a weekly queue of 30-50 traces, and export of reviewer labels against the judge.
- Traces mask emails, UK phones, bank fields, VAT numbers, postcodes and titled names before export. `MASK_BEFORE_MODEL` masks the model payload and defaults to on.
- Deterministic checks, including prompt injection, fail closed to review. Model confidence cannot authorise approval. The threat model records injection and leakage.
- New secrets load from Proton Pass. The process refuses to start without `APP_ENV`, and without `LLM_API_KEY` in staging or production. Logs redact known secrets.
- Model calls have `LLM_TIMEOUT_SECONDS`. A missing Langfuse prompt falls back to the local prompt file. Tracing export is fail-safe.
- Traces carry environment and release. Generations can record tokens, latency and `cost_gbp` for `gpt-4o-mini`. Dashboards show latency and cost, with the Langfuse cost tile labelled as US dollars.
- Azure Terraform sets a retention variable for Langfuse and Postgres backups. It is validated, not applied.
- CI runs lint, types, tests, the offline eval gate, CodeQL and pip-audit. Changes go through a pull request.

## Done

These kit-side Must gaps are implemented on this branch:

| Gap | What landed |
|---|---|
| `MASK_BEFORE_MODEL` defaults to off | Default is on. `MASK_BEFORE_MODEL=false` is an explicit opt-out and logs a warning. |
| No holdout split | Cases are split into `evals/datasets/dev/` and `evals/datasets/holdout/`, stratified by decision. The gate judges only the holdout. Tuning commands set `AP_EVAL_FORBID_HOLDOUT=1`. |
| Staging and production model ids are unpinned aliases | Staging and production use `gpt-4o-mini-2024-07-18`. Bare aliases fail validation outside local. Generations record `model_id` and `model_version`. |
| No UK GDPR retention procedure for traces and eval exports | Retention is set per environment. Local Compose defaults `LANGFUSE_INIT_PROJECT_RETENTION` to 30. `make purge-exports` deletes old exports. See `docs/data-retention.md`. |
| Acceptance criteria are not tied to a measured eval | `config/acceptance.yaml` and `make acceptance` judge the holdout with Wilson intervals and return pass, fail or inconclusive. |
| Kit is an invoice sample with reusable pieces, not a domain-neutral core | Eval, publish, compare, annotation, review, dashboards and acceptance read a domain adapter and `config/domain.yaml`. `make new-poc` scaffolds a new domain. The invoice example remains. |

The synthetic holdout is still a regression fixture, not client gold. On that holdout, `n` is 7, so `make acceptance` is inconclusive against the planning minimum of 139.

## Must

| Gap | Why | Effort | Proposed change |
|---|---|---|---|
| No client-signed gold set | The 21 cases are synthetic and were not agreed with a subject-matter expert, so they cannot support a client acceptance claim. | M | Build a labelled set with the client, record the signer, and keep the synthetic set as a regression fixture only. |
| No labelling guide or inter-annotator agreement | Two reviewers can mark the same invoice differently, and nothing measures that disagreement. | M | Write decision and cost-code rules, double-label a sample, and report agreement before treating labels as gold. |
| Judge is not calibrated on human labels | Agreement uses synthetic ratings and a 0.5 cut, which is not evidence that a model judge matches a reviewer. | M | Calibrate the judge on exported human scores, report the Wilson interval, and do not quote judge scores until that agreement is measured. |

## Should

| Gap | Why | Effort | Proposed change |
|---|---|---|---|
| Gold set is small and uneven | 21 cases, 6 approvals and 15 reviews, cannot support a ±5 point claim at p=0.9, which needs 139 cases. | M | Grow the labelled set toward the planning table in `docs/eval-stats.md`, stratified by decision and failure type. |
| No regression set separate from the demo cases | A fixed handful of edge tags is useful, but there is no frozen set of previously failed client cases. | S | Keep a regression file of confirmed failures and run it with the gate. |
| No drift monitor | Nothing compares live traffic scores or input mix with the eval set over time. | M | Track weekly decision rate, warning rate and score distributions, and alert on a shift. |
| Trace sampling is undocumented | Every run is exported. A busy pilot can fill storage and expose more personal data than the review needs. | S | Set a sampling rule per environment and record the rate on the trace. |
| Cost in pounds is incomplete | `cost_gbp` is recorded only for `gpt-4o-mini` with returned usage. Other providers and retries are not costed in sterling. | M | Record measured usage and a sourced GBP price for each configured provider, including retries. |
| No retry or fallback model path | A timeout or provider error fails the call. There is no bounded retry and no secondary model. | M | Add a small retry budget for transient errors, then fail closed to review. |
| No load or latency budget | Dashboards show p95 latency, but no agreed budget fails a run or a release. | S | Set a per-step and end-to-end latency budget and measure it on a stated load. |
| No recorded seed | Temperature 0 reduces variation, but a real provider can still change an output, and the run does not store a seed. | S | Send and record a seed where the provider supports one, and say when it does not. |
| CI does not run a real-model eval | The pull-request gate uses the offline stand-in only, so a provider or prompt regression can merge unseen. | M | Add a manually dispatched or scheduled keyed eval that publishes measured scores, and keep it out of the unkeyed gate. |
| Readout pack is a checklist, not a generated report | Handover asks for an evals report and a sterling cost sheet, but nothing assembles the measured figures. | M | Generate a readout from the eval report, Wilson intervals, and measured `cost_gbp`, with no hand-typed scores. |

## Could

| Gap | Why | Effort | Proposed change |
|---|---|---|---|
| Tags are labels, not a stratification plan | Cases carry tags, but the report does not score each stratum, so a gain on easy approvals can hide a loss on review cases. | S | Report each proportion metric by decision and by failure tag, with `n` and a Wilson interval. |
| Annotation export is not an agreement study | Export compares reviewer labels with the judge. It does not compare two reviewers with each other. | S | Add a second-reviewer export and an agreement count. |
| Comments and queues are manual | The tools exist, but no cadence ties a weekly sample to a drift or gold-set update. | S | Write the weekly review steps into the operating note once a client queue exists. |
| Local Compose retention needs an Enterprise licence to delete automatically | The Compose default now sets `LANGFUSE_INIT_PROJECT_RETENTION=30`, but self-hosted automatic deletion is an Enterprise feature. | S | Keep the documented demo value, and expire data with ClickHouse TTLs when Enterprise is absent. |
| Prompt-injection checks are phrase matches | The deterministic check catches the known phrases in the synthetic cases. A reworded injection can pass that check and still rely on the prompt. | M | Add cases with reworded injections and keep the model output behind the same deterministic approval rules. |

## Reuse for any POC

The kit is reusable as a starting copy. It is not yet a domain-neutral framework. Tracing, secrets, CI and the statistics helpers can stay. The invoice workflow, its names and its labels are wired through evals, dashboards, annotation and review.

### Generic on this branch

| Area | What is generic | Limit |
|---|---|---|
| Tracing | `src/app/tracing/` records a root trace, nested observations, levels, environment and release, and fails safe if export fails. | The invoice pipeline chooses the observation names. |
| Warnings | Observation `WARNING` and `ERROR`, plus a status message, are tracer features. | The invoice pipeline decides when to raise them. |
| Scores | `tracer.score` can attach any score name. | The names written by the sample are listed below. |
| Evals | JSONL loading of `id`, `input`, `expected`, `tags`, `source` and `licence`. The gate fails on a point-estimate regression. `make eval-prove` is a pattern, but it patches the invoice decision function. | Scorers and the workflow call are invoice-specific. |
| Confidence intervals | `evals/stats.py` Wilson intervals, exact McNemar, verdicts and sample-size planning do not depend on invoices. | `evals/run_offline.py` hard-codes `cost_code_exact`, `decision_exact` and `retrieval_exact`. |
| Dashboards | `src/app/dashboards.py` provisions whatever widgets are in the JSON definition. | `config/dashboards.v1.json` names invoice observations and scores. |
| Secrets | Fail-closed settings, Proton Pass loading, and the PowerShell and shell wrappers. | None of this is invoice-specific. |
| CI | Lint, types, tests, the offline eval gate, CodeQL and pip-audit. The workflows do not name invoices. | The eval gate runs the invoice offline workflow. |
| Prompts and models | Versioned prompt files, local fallback, prompt sync, and `config/models.yaml`. | The shipped prompt is `invoice_cost_code`. `chat_system.v1.txt` is generic. |
| Masking | Email, UK phone, bank, VAT, postcode and titled-name patterns. | Sensitive keys include `supplier_name`, `supplier_email`, `supplier_phone` and `supplier_address`. |
| Deploy | Local Langfuse Compose and Azure Terraform. | None of this is invoice-specific. |

### Tied to the invoice example

| Area | Invoice-specific parts |
|---|---|
| Pipeline steps | `src/app/invoice/`: `invoice.process`, `policy.retrieve`, `cost_code.suggest`, `cost_code.suggest_repeat`, `invoice.totals`, `policy.checks`. CLI is `python -m app --invoice`. |
| Checks | `invoice_totals`, `currency_gbp`, retrieval presence, relevance, freshness, conflict, auto-approve score and margin, vague description, model cost code, confidence, code in policy, code matches top policy, rationale consistency, self-consistency, `amount_limit`, and invoice phrase injection. Settings include `AUTO_APPROVE_LIMIT_GBP` and retrieval thresholds tuned on the invoice set. |
| Dataset schema | `evals/datasets/dev/invoice_cases.jsonl` and `evals/datasets/holdout/invoice_cases.jsonl` expect invoice input fields and `expected.cost_code`, `expected.decision`, `expected.policy_ids`. Fixtures live in `data/invoices/` and `data/policies/policies.json`. |
| Metric names | `cost_code_exact`, `decision_exact`, `retrieval_exact`, plus Wilson score names derived from those. Judge prompt asks for invoice cost-code rationale quality. |
| Trace scores | `retrieval_top_score`, `retrieval_relevant`, `policy_checks_passed`, `model_confidence`, `decision`, `approval_basis`. `approval_basis` values include `blocked_code_mismatch` and `blocked_vague`. |
| Human review | Queues `invoice-human-review` and `Invoice review - weekly sample`. Scores `human_cost_code_correct`, `human_decision_correct`, `human_review_note_quality`. Annotation samples roots named `invoice.process` and reads `cost_code.suggest`. Review rows store `invoice_id`, `cost_code` and the invoice payload. |
| Prompts | `prompts/invoice_cost_code.v1.txt` and `v2.txt` require JSON `cost_code`, `confidence` and `rationale`. |
| Dashboard labels | `Invoice quality cost speed errors`, `Invoice observation count`, `Invoice total cost`, `Invoice p95 latency`, `Invoice error count`, `Client invoice count`, `cost_code_exact`, `human_cost_code_correct`, and filters on `invoice.process`, `cost_code.suggest`, `invoice.totals` and `cost_code.suggest_repeat`. |
| Deck | The weekly client deck is not on this branch. There are no deck labels here to reuse or replace. |

### Must plan: separate core from example domain

This was the plan before the split. The pieces:

| Piece | Effort | Proposed change |
|---|---|---|
| Domain-adapter interface | L | One adapter loads cases, runs one case, returns predicted fields, and declares metric names, observation names, prompt name and dataset name. The invoice package becomes the first adapter. Eval, publish, compare, annotation and review call the adapter, not `process_invoice_payload`. |
| Config-driven metric names and labels | M | Move proportion metric names, dashboard titles, queue names, root observation name and human score names into domain config. Dashboard JSON and `make langfuse-setup` read that config. |
| `new-poc` scaffold command | M | Add `make new-poc` and a PowerShell equivalent that writes a domain stub, an empty labelled dataset, a prompt fallback, and dashboard labels, without copying invoice checks. |
| Keep the invoice example | S | Leave the current invoice adapter, dataset and dashboards as the worked example, and document which files a new POC replaces. |

The split above is now in the kit. A new POC still has to implement `run_case` and replace the invoice review payload and judge prompt. See `docs/new-poc.md`.

## Out of scope for this review

The weekly client deck is not on `main`. Pillow advisories on that separate change are not part of this kit review.
