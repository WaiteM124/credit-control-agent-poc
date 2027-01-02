# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- POC - Sign-off dashboard widgets now use NUMBER, HORIZONTAL_BAR, and PIVOT_TABLE instead of LINE_TIME_SERIES to avoid plotting periods without evaluation runs as 0, which created misleading spikes that looked like accuracy dropping to zero. The three accuracy widgets are now NUMBER tiles, and the CI bounds are consolidated into a single "Accuracy with 95% CI" pivot table showing all metrics with their confidence intervals. Widget count reduced from 10 to 9.
- Evaluation statistics (Wilson intervals, McNemar tests, sample-size planning) now use [setec-evals](https://github.com/WaiteM124/setec-evals), a reusable package extracted from this repository. The `evals/stats.py` module re-exports the functions for backward compatibility.

### Added

- Statistics guide for stakeholders: `docs/statistics-guide.md` explains Wilson intervals, McNemar tests, sample-size planning, acceptance gates, and hard vs statistical gates in plain English with worked examples. Linked from the README.
- Langfuse score comments now include human-readable descriptions explaining what each Wilson interval means (e.g. "Suggested cost code matched the expected code: 7/7 correct (100.0%). 95% confidence interval: 64.6%-100.0%.").
- Regression tests for invalid amounts (negative, zero, non-finite), model confidence validation (values outside [0,1], booleans, infinity), and Langfuse URL precedence.
- POC - Sign-off dashboard for non-technical client sign-off: accuracy trends with CI bounds, gate verdicts, and sample sizes. See `docs/dashboards.md` and `docs/eval-stats.md`.
- Acceptance gate verdict scores (`gate_overall`, `gate_<criterion-id>`, `gate_<criterion-id>_threshold`) published from full holdout runs via `make eval-publish`.
- Plain-English CI summaries in experiment descriptions and score comments, discoverable in the Langfuse 4.107 experiment view. See `docs/eval-stats.md` for where to find them.
- `mask_before_model` and `masking_note` fields in `make eval-publish` output, so the publish command accurately reports the masking status.

### Fixed

- Local provider tool results are normalised before inspection, so `get_aged_debt` Pydantic objects populate `target_invoice_ids` and disputed chases fail the safety gate.
- Policy-blocked or empty action tool calls no longer terminate the local agent loop.
- The safety gate fails proposals whose `check_credit_policy` result failed (`policy_check_failed`) and chasers or stops against vulnerable or insolvent customers (`chase_vulnerable_or_insolvent`).
- Added the `no_action` tool, mapped to the gold `no_action` label.
- Training customer IDs are no longer reused within a process, so `test_unique_ids` cannot fail on a random collision.
- Categorical scores now pass the string value via `value=` with `data_type="CATEGORICAL"`, not the rejected `string_value=` parameter. This fixes SDK 5.4.0 compatibility.
- Experiment results are now matched with cases by ID, not by position. This prevents false comparison results when Langfuse returns items in a different order.
- Removed the unsupported `PATCH /api/public/experiments/{id}` call that returned 404 on Langfuse 4.107. The plain-English summary is set in the experiment description at creation time and is available in Wilson score comments and metadata.
- `langfuse-setup` no longer aborts when score configs exist with fewer categories than wanted. It reuses the existing config with a warning, since Langfuse configs are immutable.
- Dashboard provisioning is now idempotent: existing dashboards/widgets without the POC marker are skipped with a warning instead of aborting setup.
- Dashboard widgets `Sign-off gate verdicts by criterion` and `Sign-off comparison verdicts` now use `PIVOT_TABLE` chart type with two dimensions (name x stringValue), so Langfuse 4.107 accepts them and verdicts are readable. Previously these failed with HTTP 400 "Only pivot table widgets can have multiple dimensions".
- `langfuse-setup` now prints a clear summary at the end listing created/updated/skipped/failed counts, and exits non-zero (exit code 1) on genuine dashboard provisioning failures, not just expected skips of unmarked pre-existing objects.
- Negative and zero amounts no longer auto-approve. The `positive_amount` rule blocks any invoice with gross_amount ≤ 0.
- Professional services invoices (which have `max_auto_approve_gbp: 0`) now correctly route to review instead of auto-approving. The `amount_limit` rule fails when the policy limit is zero, regardless of invoice amount.
- Model confidence values outside [0, 1], booleans, NaN, and infinity now fail closed to human review with a descriptive error message. Only finite numbers between 0 and 1 inclusive are accepted.
- Invoice amounts (net, VAT, gross) are validated at the schema level: non-finite values (NaN, infinity) fail validation and route to review.
- `.env.example` no longer sets `LANGFUSE_BASE_URL`, so an exported `LANGFUSE_HOST` from the shell is not silently overridden. Precedence is documented.
- `Settings.langfuse_url()` now normalises trailing slashes to prevent URL concatenation errors.

### Changed

- Approval basis categories now include `blocked_invalid_amount` and `blocked_amount_limit` for clearer trace diagnosis.
- Domain-agnostic eval machinery from the facilities dry run: subset metric denominators, `make eval-model`, saved predictions, `--from-report` publish, stratified `--limit`, `LLM_MODEL`, fail-closed local provider, dataset upload, project preflight, Proton Pass Login-item key loading, and a Windows PowerShell quick start.
- Model eval progress output and checkpoint resume. Compare uses the intersection of shared case ids. Acceptance and eval reports include review confusion, auto-routing accuracy and per-tag Wilson breakdowns.
- Saved eval reports store masked traces so publish can reconstruct retrieval and generation observations without calling the model again.

### Changed

- `pydantic` is pinned to 2.13.4 while Langfuse SDK 5.4.0 still imports `pydantic.v1`.
- Invoice pipeline and adapter keep invoice names even if another domain is active.
- Prompt sync, dashboards, score configs and compare fields read the active domain.

- Reusable Langfuse tracing kit with masking, typed nested observations, and fail-safe export.
- Sample invoice workflow that retrieves policy text, suggests a cost code, and approves only when deterministic checks pass.
- Versioned Langfuse prompts with labels, local fallback, and `make prompt-sync`.
- Synthetic eval dataset, exact scorers, prompt comparison, labelled offline judge, and Langfuse dataset publish.
- Human review queue, a route to add reviewed cases to the dataset, and dashboard setup with documented manual steps.
- Local Docker Compose for self-hosted Langfuse 4.107.0.
- Azure UK South Terraform for private Langfuse, validated only.
- Guides for plugging in a new proof of concept, debugging from a trace, and a five-minute demo.
- Optional `MASK_BEFORE_MODEL` setting, extra synthetic eval cases, and a local CPU model path.
- CodeQL analysis that fails on findings even when code scanning is not enabled.
- Observation WARNING and ERROR levels, run scores, and `RETRIEVAL_MIN_SCORE` so weak retrieval is visible in the Langfuse trace list.
- Proton Pass loading for new secrets: `.env.pass.example`, fail-closed checks, and cross-platform `pass-cli` runners. Existing `.env` keys are unchanged.
- Secret wrappers now run child `python`, `python3` and `py` commands with the virtualenv interpreter.
- Auto-approve settings `RETRIEVAL_AUTO_APPROVE_MIN_SCORE`, `RETRIEVAL_AUTO_APPROVE_MARGIN`, `MIN_DESCRIPTION_CONTENT_WORDS` and `SELF_CONSISTENCY_ENABLED`.
- Trace score `approval_basis`, recorded with `model_confidence`.
- Human annotation score configs, weekly sample queue, and export of measured reviewer labels against the judge. See `docs/annotation.md`.
- POC best-practice standard in `docs/poc-best-practice.md`, linked from the README, AGENTS.md, and Cursor core rules.
- Versioned Langfuse dashboards `POC - Client overview` and `POC - Engineering`, provisioned with `make dashboards` or `scripts/dashboards.ps1`. See `docs/dashboards.md` and ADR-009.
- Eval proportions report `n` and a 95% Wilson interval. `make compare` runs a paired exact McNemar comparison. See `docs/eval-stats.md` and ADR-010.
- `docs/gap-review.md` audits the kit against client POC practice for evals, tracing and delivery, including which parts are reusable and which are tied to the invoice example.
- Development and locked holdout dataset splits. The eval gate judges only the holdout. Tuning commands set `AP_EVAL_FORBID_HOLDOUT=1`.
- Acceptance template in `docs/acceptance-criteria.md` and `config/acceptance.yaml`, judged by `make acceptance` with Wilson intervals.
- Retention periods in `config/retention.yaml`, `docs/data-retention.md`, and `make purge-exports` with a PowerShell equivalent.
- Domain-adapter interface, `config/domain.yaml`, and `make new-poc` with a PowerShell equivalent. See `docs/new-poc.md` and ADR-016.

### Changed

- Auto-approval no longer treats a high model self-reported confidence as sufficient. Confidence below `CONFIDENCE_THRESHOLD` still routes to review. Approval also needs a stronger retrieval score and margin, a specific description, a cost code that matches the top retrieved policy, and a consistent rationale. Optional self-consistency sampling stays off by default.
- When those checks block approval, `policy.checks` and `invoice.process` are `WARNING`.
- Eval gate now scores the invoice workflow against a committed baseline and proves a worsened version fails.
- Repository purpose, AGENTS.md and README now describe this private starter kit.
- `pydantic-settings` 2.14.2 and `pytest` 9.0.3, to clear known advisories.
- Prompt comparison uses the configured provider, so a real model can show a difference between versions.
- Prompt comparison now reports confidence and rationale as well as cost code and decision.
- Request logs go to stderr so `python -m app` can print the result JSON on stdout.
- Generation traces now mask known invoice field values inside stored prompt text.
- `retrieval_relevant` now uses configurable `RETRIEVAL_MIN_SCORE` instead of a hardcoded `0.1`. The default remains `0.1`. The model is still called when retrieval is weak, so the generation stays on the trace.
- Dashboard setup now creates or updates widgets by name from `config/dashboards.v1.json`, including the original `Invoice quality cost speed errors` dashboard.
- Run scores attach to `cost_code.suggest`, and traces carry `prompt-version:` and `prompt-label:` tags so engineering widgets can split scores.
- `MASK_BEFORE_MODEL` now defaults to on. Setting it to `false` is an explicit opt-out and logs a warning.
- Staging and production model ids are pinned to `gpt-4o-mini-2024-07-18`. Bare aliases fail validation outside local. Generations record `model_id` and `model_version`.
- Local Compose defaults `LANGFUSE_INIT_PROJECT_RETENTION` to 30 days.
- The offline eval baseline is the measured holdout score, with `n` and Wilson intervals. Synthetic cases remain a regression fixture, not client gold.

### Removed

- Unused AWS Terraform skeleton. This kit targets a client's Azure tenant; see ADR-006.

## [0.1.0] - 2026-11-26

### Added

- Initial engineering-standards template: AGENTS.md, Cursor rules, PR template, lint/test CI, offline eval gate, and a minimal Python skeleton.
