# Operator Runbook

Generic operator runbook for POCs built from the langfuse-poc-starter template. This runbook applies to any proof of concept that uses the template's tracing, eval, review and deployment kit. POC-specific details (dataset names, metric IDs, dashboard URLs) belong in `docs/RUNBOOK-APPENDIX.md`; see the template at `docs/RUNBOOK-APPENDIX.template.md`.

All project names, dataset names, metric names and gate thresholds are read from `config/domain.yaml` and `config/acceptance.yaml`. Never hardcode them in commands or scripts.

---

## Conventions

Commands are shown for both platforms:

| Platform | Shell | Notes |
|----------|-------|-------|
| **Linux / macOS / CI** | Bash with `make` | Assumes the venv is active (`source .venv/bin/activate`) |
| **Windows PowerShell** | PowerShell without `make` | Uses `.\.venv\Scripts\python.exe` directly |

Exit codes from eval commands:

| Code | Meaning |
|------|---------|
| `0`  | Pass |
| `1`  | Fail (regression, gate criterion failed) |
| `2`  | Inconclusive (sample too small or interval spans threshold) |

---

## 0. Prerequisites

**Purpose:** Prepare the local environment so eval, tracing and publishing commands work against the correct Langfuse project with valid credentials.

### Steps

1. **Pull latest code:**

   ```bash
   git pull origin main
   ```

2. **Create and activate a virtual environment:**

   Linux / macOS:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   Windows PowerShell:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies:**

   Linux / macOS:
   ```bash
   make install
   ```

   Windows PowerShell:
   ```powershell
   pip install -e ".[dev]"
   ```

4. **Start local Langfuse (Docker required):**

   Linux / macOS:
   ```bash
   make langfuse-up
   ```

   Windows PowerShell:
   ```powershell
   docker compose -f deploy\langfuse\docker-compose.yml --env-file deploy\langfuse\.env up -d
   ```

   Langfuse 4.x runs at `http://localhost:3000`. The first run generates throwaway credentials in `deploy/langfuse/.env`.

5. **Create a Langfuse project for this POC:**

   Open `http://localhost:3000`, sign in with the credentials from `deploy/langfuse/.env`, and create a project whose name matches `langfuse_project_name` in `config/domain.yaml`. Record the public and secret keys.

6. **Store keys in Proton Pass and load them:**

   Create a Login item in Proton Pass:
   - **Title:** the value of `langfuse_project_name` from `config/domain.yaml`
   - **Username:** the Langfuse public key
   - **Password:** the Langfuse secret key

   Linux / macOS:
   ```bash
   python -m app.load_langfuse_keys --item "<POC-project-name>" -- python -m app.preflight
   ```

   Windows PowerShell (dot-source to keep keys in session):
   ```powershell
   . .\scripts\load-langfuse-keys.ps1 -Item "<POC-project-name>"
   .\scripts\preflight.ps1
   ```

   Alternatively, for throwaway local development, export the keys from `deploy/langfuse/.env`:

   Linux / macOS:
   ```bash
   set -a
   source deploy/langfuse/.env
   set +a
   export LANGFUSE_PUBLIC_KEY="$LANGFUSE_INIT_PROJECT_PUBLIC_KEY"
   export LANGFUSE_SECRET_KEY="$LANGFUSE_INIT_PROJECT_SECRET_KEY"
   export LANGFUSE_BASE_URL=http://localhost:3000
   ```

   Windows PowerShell:
   ```powershell
   # Parse deploy/langfuse/.env manually or set directly:
   $env:LANGFUSE_PUBLIC_KEY = "<value from .env>"
   $env:LANGFUSE_SECRET_KEY = "<value from .env>"
   $env:LANGFUSE_BASE_URL = "http://localhost:3000"
   ```

7. **Sync prompts and configure Langfuse:**

   Linux / macOS:
   ```bash
   make prompt-sync
   make langfuse-setup
   make dashboards
   ```

   Windows PowerShell:
   ```powershell
   .\.venv\Scripts\python.exe -m app.prompt_sync
   .\.venv\Scripts\python.exe -m app.langfuse_setup
   .\scripts\dashboards.ps1
   ```

### What good looks like

- `make preflight` or `.\scripts\preflight.ps1` exits `0` and prints project identity, model reachability, and dataset counts.
- `http://localhost:3000` shows the POC project with score configs, annotation queues, and dashboards.

### Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `pass-cli could not read` | Item title mismatch or not logged in | Check item title matches `langfuse_project_name`; run `pass-cli login` |
| `Langfuse keys are required` | Env vars not set | Re-run key loading step |
| `Project name mismatch` | Keys point at wrong project | Create correct project or update keys |
| Docker not starting | Port 3000 in use | Stop conflicting service or change Langfuse port |

---

## 1. Publish a Baseline Run

**Purpose:** Run the offline eval gate, confirm it passes, and establish a baseline for comparison.

### Steps

Linux / macOS:
```bash
make eval
```

Windows PowerShell:
```powershell
$env:APP_ENV = "local"
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe evals/run_offline.py
```

The eval reads only the locked holdout split and scores against `evals/baseline.json`.

### Where reports land

| Path | Contents |
|------|----------|
| `evals/reports/latest.json` | Full JSON report with per-case predictions, outcomes, and proportions |
| `evals/reports/latest.md` | Markdown summary table with Wilson intervals |

### Verdicts and exit codes

| Exit code | Verdict | Meaning |
|-----------|---------|---------|
| `0` | Pass | All metrics meet or exceed baseline |
| `1` | Fail | At least one metric regressed |

The eval gate uses point estimates against the baseline, not Wilson lower bounds, because small holdouts cannot prove a true rate of 100%.

### What good looks like

```
Eval gate passed.
```

All metrics in `current` match or exceed `baseline`. Threshold warnings may appear if the Wilson interval spans the baseline; this is informational, not a failure.

### Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `missing metric` | Domain config changed | Update `evals/baseline.json` |
| `< baseline` | Real regression or code change | Investigate; re-run `make eval-prove` to confirm gate catches regressions |

---

## 2. Tracing: Anatomy of a Trace

**Purpose:** Understand the structure of a single trace so operators can debug failed runs.

### Trace structure

Each business transaction creates one root trace. The root observation name is configured in `config/domain.yaml` as `root_observation`. Nested under it are typed observations:

| Observation type | Example name | Role |
|------------------|--------------|------|
| `retriever` | `policy.retrieve` | Evidence lookup |
| `generation` | `cost_code.suggest` | Model inference |
| `tool` | `invoice.totals` | External or computed data |
| `guardrail` | `policy.checks` | Deterministic rules |

### Standard trace scores

| Score name | Type | Meaning |
|------------|------|---------|
| `retrieval_top_score` | numeric | Highest retrieval similarity |
| `retrieval_relevant` | boolean | Top score meets `RETRIEVAL_MIN_SCORE` |
| `policy_checks_passed` | boolean | All deterministic checks passed |
| `model_confidence` | numeric | Model self-reported confidence |
| `decision` | categorical | Final routing outcome |
| `approval_basis` | categorical | Why approved or blocked |

### Fail-closed confidence threshold

The `CONFIDENCE_THRESHOLD` setting (default `0.7`) determines the floor for model confidence. Values below this threshold route the case to human review. However, meeting or exceeding the threshold is not sufficient for auto-approval; deterministic evidence checks must also pass.

### What good looks like

A passing trace shows:
- Root observation with `DEFAULT` level
- All guardrail observations at `DEFAULT`
- `policy_checks_passed` = `true`
- `decision` = the configured `auto_decision` value

### Troubleshooting

| Trace signal | Likely cause |
|--------------|--------------|
| Root or guardrail at `WARNING` | A check failed; read `statusMessage` |
| `retrieval_relevant` = `false` | Top retrieval score below `RETRIEVAL_MIN_SCORE` |
| `approval_basis` starts with `blocked_` | Deterministic check refused auto-approval |

See `docs/debug-from-trace.md` for worked examples.

---

## 3. Slicing by Tags

**Purpose:** Filter traces and eval results by case tags (e.g. `edge`, `adversarial`, `injection`).

### Configured edge tags

Tags are configured in `config/domain.yaml` under `edge_tags`. The eval reports per-tag breakdowns with their own `n` and Wilson intervals.

### Filtering in Langfuse

1. Open the **Traces** list.
2. Use the **Tags** filter to select one or more tags.
3. Combine with **Level** filter (`WARNING`) to find flagged edge cases.

### Filtering eval results

The eval report JSON includes a `per_tag` block:

```json
"per_tag": {
  "edge": { "n": 4, "metrics": { ... } },
  "adversarial": { "n": 1, "metrics": { ... } }
}
```

### What good looks like

Each tag shows its own Wilson interval. A 100% score on 2 adversarial cases has a wide interval (34%-100%), which is expected for small subsets.

---

## 4. Datasets: Dev vs Holdout Split

**Purpose:** Understand the split between development and holdout datasets.

### Split rules

| Split | Purpose | Protected |
|-------|---------|-----------|
| `dev` | Inspection, tuning, iteration | No |
| `holdout` | Gate, sign-off, acceptance | Yes |

The holdout is locked. Commands that tune (e.g. `make eval-dev`, `make eval-compare`, `make eval-judge`) set `AP_EVAL_FORBID_HOLDOUT=1` and refuse to read it.

### Dataset location

Datasets are JSONL files under `evals/datasets/dev/` and `evals/datasets/holdout/`. Each case has:

- `id`: unique identifier
- `input`: the case payload
- `expected`: labelled outcomes
- `tags`: list of tags for slicing
- `source`: data provenance
- `licence`: data licence

### Stratified split

`make split-dataset INPUT=path/to/cases.jsonl` splits a new dataset. Within each expected decision, cases are sorted by ID and every third case goes to holdout.

### What good looks like

Both splits have cases. `make eval-dev` runs without error. `make eval` reads only holdout.

---

## 5. Experiments View and Saved Column Views

**Purpose:** Use Langfuse Experiments to compare runs side by side.

### Publishing an experiment

Linux / macOS:
```bash
make eval-publish
```

Windows PowerShell:
```powershell
.\scripts\eval-publish.ps1
```

### Viewing experiments

1. Open Langfuse and go to **Experiments** in the left sidebar.
2. Select the dataset (configured as `dataset_name` in `config/domain.yaml`).
3. Click a run to see per-item results and scores.

### Saved column views

Langfuse supports saved column configurations. For sign-off views, show:
- Item ID
- Expected fields
- Predicted fields
- Per-metric scores (0/1)
- Wilson scores and CI bounds

The POC - Sign-off dashboard provides a pre-configured view.

---

## 6. Scores: Per-Item and Per-Run Naming Scheme

**Purpose:** Understand how scores are named and structured.

### Per-item scores (on each dataset item)

For each metric configured in `config/domain.yaml`:
- `<metric>`: 0.0 or 1.0 (exact match)
- `hard_gate`: optional flag when a hard-gate criterion fails

### Per-run scores (on the experiment run)

| Score name | Type | Content | Metadata |
|------------|------|---------|----------|
| `<metric>` | numeric | Point estimate (rate) | — |
| `<metric>_ci` | numeric | Wilson CI lower bound | — |
| `gate_overall` | categorical | pass/fail/inconclusive | — |
| `gate_<criterion-id>` | categorical | Per-criterion verdict | threshold, rate, n, ci_low, ci_high, hard_gate |
| `subset_<tag>_<metric>` | numeric | Rate on tagged subset | n, successes, ci_low, ci_high |
| `compare_<metric>` | categorical | McNemar verdict vs baseline | p_value, fixed, broken, both_right, both_wrong, n_paired |
| `samples_needed_<metric>` | numeric | Extra cases for decisive verdict | metric, threshold, n, successes, rate, direction, current_verdict, split |
| `samples_needed_<tag>_<metric>` | numeric | Extra cases for subset verdict | tag, metric, threshold, n, successes, rate, direction, current_verdict |

### Design principle

Keep the score set small. Put detail (successes, CI bounds, thresholds, notes, p-values, fixed/broken counts) in score metadata rather than creating many score names. Dashboards read point estimates; operators find detail in the score metadata panel.

---

## 7. Statistics of Sign-off

**Purpose:** Understand the statistical framework for acceptance decisions.

### Wilson intervals

Every proportion metric is reported with a 95% Wilson score interval. This interval shows where the true accuracy probably lies given the observed successes and sample size.

Example: 7/7 correct gives rate 1.0 but Wilson interval 0.6457-1.0000. The interval is wide because `n` is small.

### Why 100% thresholds are never used

A 100% threshold cannot pass a statistical gate because the Wilson lower bound is always below 1.0 for finite `n`. Even 139/139 correct has a lower bound of approximately 0.9733.

### Statistical gates vs zero-tolerance hard gates

| Gate type | Behaviour | Use case |
|-----------|-----------|----------|
| Statistical | Uses Wilson interval; inconclusive when interval spans threshold | Metrics with natural variance |
| Hard | Fails immediately if point estimate < threshold | Security invariants (e.g. never approve negative amounts) |

Configure hard gates in `config/acceptance.yaml` with `hard_gate: true`.

### minimum_n and sample-size planning

The `minimum_n` field in acceptance criteria sets the floor below which the gate is inconclusive. Use `make sample-size` or `setec-evals` to plan sample sizes:

Linux / macOS:
```bash
make sample-size
```

Windows PowerShell:
```powershell
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe evals/sample_size.py
```

Output:
```
Planning n for a 95% Wald half-width at p=0.9
margin_points  n
±5             139
±3             385
±2             865
```

For ±5 points at 90% accuracy, collect at least 139 cases.

### Samples needed scores

After each eval publish, the system also publishes `samples_needed_<metric>` scores that estimate how many additional cases are required to reach a decisive verdict. These scores use the `suggest_next_samples` function from `setec-evals`, which projects forward from the current success rate using Laplace smoothing.

| Score value | Meaning |
|-------------|---------|
| `0` | Verdict is already decisive (pass or fail) |
| positive integer | Extra cases needed to reach a decisive verdict |
| `-1` | Verdict is unreachable at the current success rate |

For tagged subsets, `samples_needed_<tag>_<metric>` scores provide per-subset estimates (e.g. `samples_needed_edge_cost_code_exact`).

These scores help operators plan data collection: if the gate is inconclusive, check the samples_needed scores to see how many more cases to collect. If a score is `-1`, the current rate cannot reach the threshold even with infinite data.

### What good looks like

Acceptance verdicts are `pass` (interval above threshold) or `fail` (clearly below). `inconclusive` means collect more data before deciding.

See `docs/statistics-guide.md` for plain-English explanations and `docs/eval-stats.md` for technical reference.

---

## 8. Comparing Runs: --compare-to and McNemar

**Purpose:** Compare two eval runs to determine if one is significantly better.

### Offline comparison

Linux / macOS:
```bash
make compare RUN_A=evals/reports/latest.json RUN_B=evals/reports/prompt-v2.json
```

Windows PowerShell:
```powershell
.\scripts\compare.ps1 -RunA evals\reports\latest.json -RunB evals\reports\prompt-v2.json
```

### McNemar test output

The report shows for each metric:
- **fixed:** cases wrong in A, correct in B
- **broken:** cases correct in A, wrong in B
- **both_right:** both correct
- **both_wrong:** both wrong
- **p_value:** exact McNemar two-sided p-value
- **verdict:** `better`, `worse`, or `not distinguishable at this sample size`

### Publishing comparison scores

Linux / macOS:
```bash
make eval-publish COMPARE_TO=evals/reports/baseline.json
```

Windows PowerShell:
```powershell
.\scripts\eval-publish.ps1 -FromReport evals\reports\model-holdout.json
# Then manually run comparison if needed
```

This publishes `compare_<metric>_verdict` and related scores to Langfuse.

### What good looks like

The verdict `better` means B is significantly better than A at α=0.05. `not distinguishable` means insufficient evidence of difference.

---

## 9. Dashboards

**Purpose:** Use pre-provisioned dashboards for monitoring and sign-off.

### Standard dashboards

| Dashboard | Audience | Content |
|-----------|----------|---------|
| `<overview_dashboard>` | Operators | Volume, cost (USD), latency, errors, quality scores |
| POC - Client overview | Client managers | Automation vs review, human accuracy, cost per transaction |
| POC - Engineering | Builders | Step latency, WARNING counts, retrieval score, prompt version analysis |
| POC - Sign-off | Sign-off | Accuracy with CI, gate verdicts, sample sizes, subset accuracy, comparison verdicts |

The overview dashboard name is configured in `config/domain.yaml` as `overview_dashboard`. Dashboard IDs are instance-specific and belong in `docs/RUNBOOK-APPENDIX.md`.

### Provisioning dashboards

Linux / macOS:
```bash
make dashboards
```

Windows PowerShell:
```powershell
.\scripts\dashboards.ps1
```

### Pruning stale widgets

When the dashboard spec changes (widgets renamed or removed), old widgets remain in Langfuse. Use `--prune` to remove provisioner-owned widgets not in the current spec.

Dry-run (lists widgets without deleting):

Linux / macOS:
```bash
python -m app.dashboards --prune
```

Windows PowerShell:
```powershell
.\.venv\Scripts\python.exe -m app.dashboards --prune
```

Actually delete (with `--confirm`):

Linux / macOS:
```bash
python -m app.dashboards --prune --confirm
```

Windows PowerShell:
```powershell
.\.venv\Scripts\python.exe -m app.dashboards --prune --confirm
```

Only widgets with this POC's marker in their description are pruned. Widgets created manually or by other projects are left alone.

### What good looks like

All four dashboards appear in Langfuse under **Dashboards**. Widgets show data after `make eval-publish` or after running traced transactions.

### Finding detail in score metadata

The reduced score set puts sample counts (n), CI bounds, thresholds, p-values, and fixed/broken counts in score metadata rather than separate scores. To view this detail:

1. Open an experiment run in Langfuse.
2. Click a score name to expand it.
3. Select the **Metadata** tab to see structured fields.
4. The **Comment** field provides a plain-English summary.

The Sign-off dashboard widgets reference `<metric>`, `<metric>_ci`, `gate_*`, `subset_*`, and `compare_*` scores. For detail, drill into the metadata.

---

## 10. Failure Drills

**Purpose:** Demonstrate that gates fail as expected without editing gold data.

### Drill environment variables and CLI flags

| Variable / CLI flag | Effect | Default |
|---------------------|--------|---------|
| `EVAL_DRILL_DEGRADE_FRACTION` / `--drill-degrade-fraction` | Fraction of cases (0.0-1.0) to mark wrong | `0` (off) |
| `EVAL_DRILL_FORCE_HARD_FAIL` / `--drill-force-hard-fail` | When `1` / present, force at least one case wrong | `0` / absent (off) |

Environment variables and CLI flags both work. CLI flags take precedence. These flags are TEST-ONLY. Never commit them to `.env` or use in production.

### Demonstrating a statistical gate failure

Linux / macOS (using env var):
```bash
EVAL_DRILL_DEGRADE_FRACTION=0.5 make eval
```

Linux / macOS (using CLI flag):
```bash
python evals/run_offline.py --drill-degrade-fraction 0.5
```

Windows PowerShell:
```powershell
$env:EVAL_DRILL_DEGRADE_FRACTION = "0.5"
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe evals/run_offline.py
$env:EVAL_DRILL_DEGRADE_FRACTION = ""
```

With 50% degradation on a 7-case holdout, expect metrics to fall below baseline.

### Demonstrating a hard gate failure

The template ships with a hard gate criterion (`decision-hard`) in `config/acceptance.yaml`. This zero-tolerance gate fails immediately if any case is wrong. Test it with:

Linux / macOS (using env var):
```bash
EVAL_DRILL_FORCE_HARD_FAIL=1 make acceptance
```

Linux / macOS (using CLI flag):
```bash
python evals/acceptance.py --drill-force-hard-fail
```

Windows PowerShell:
```powershell
$env:EVAL_DRILL_FORCE_HARD_FAIL = "1"
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe evals/acceptance.py
$env:EVAL_DRILL_FORCE_HARD_FAIL = ""
```

The hard gate fails because `EVAL_DRILL_FORCE_HARD_FAIL` marks one case wrong, and `hard_gate: true` has zero tolerance.

### Demonstrating an inconclusive verdict

Run acceptance on a subset smaller than `minimum_n`:

Linux / macOS:
```bash
make eval-model ARGS='--limit 5'
make acceptance ARGS='--report evals/reports/model-holdout-limit5.json'
```

### Built-in worsened workflow drill

The adapter's `worsened()` context manager can be exercised with:

Linux / macOS:
```bash
make eval-prove
```

This runs the eval with a deliberately broken decision function and expects the gate to fail. Exit code 0 means the gate correctly caught the regression.

### What good looks like

- Drill runs show `DRILL ACTIVE` in the note and report.
- Exit code is `1` (fail) or `2` (inconclusive) as expected.
- Removing the env var and re-running `make eval` returns to pass.

### Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Drill has no effect | Env var not set in shell | Check `echo $EVAL_DRILL_DEGRADE_FRACTION` |
| Gate still passes | Fraction too low | Increase to 0.5 or higher |

---

## 11. Human Annotation and Annotation Queues

**Purpose:** Collect structured human judgements on traces.

### Annotation queues

Two queues are provisioned by `make langfuse-setup`:

| Queue | Purpose |
|-------|---------|
| `<review_queue>` | Low-confidence and failed cases for immediate review |
| `<weekly_queue>` | Weekly SME sample for ongoing calibration |

Queue names are configured in `config/domain.yaml` as `review_queue` and `weekly_queue`.

### Human scores

| Score name | Type | Purpose |
|------------|------|---------|
| `<human_decision_score>` | boolean | Decision correctness |
| `<human_task_score>` | boolean | Task output correctness |
| `<human_note_score>` | categorical | Rationale quality (good/acceptable/poor) |

Score names are configured in `config/domain.yaml`.

### Sampling traces to the weekly queue

Linux / macOS:
```bash
make annotation-sample
```

Windows PowerShell:
```powershell
.\.venv\Scripts\python.exe -m app.annotation sample --limit 40 --filter recent
```

### Exporting annotations

Linux / macOS:
```bash
make annotation-export
```

Windows PowerShell:
```powershell
.\.venv\Scripts\python.exe -m app.annotation export
```

Output goes to `var/annotation_agreement.json`.

### What good looks like

Reviewers score traces in Langfuse. Export shows `n_annotated_traces` > 0 and agreement metrics when comparing with judge scores.

---

## 12. Holdout Hygiene

**Purpose:** Maintain the integrity of the holdout for sign-off.

### Rules

1. **Tune on dev only.** Use `make eval-dev` or `AP_EVAL_FORBID_HOLDOUT=1` for tuning.
2. **Sign off on holdout.** Run `make eval` and `make acceptance` for gate decisions.
3. **Treat holdout as spent once used for fixes.** If a fix was informed by holdout results, the holdout is no longer independent.

### setec-evals exposure tracking

The `setec-evals` package provides `record_exposure` and `gold_set_exposure` score functions for tracking holdout exposure. This template does not currently wire them in. If exposure tracking is required:

1. Install `setec-evals` (already a dependency).
2. Add exposure recording calls after each holdout evaluation.
3. Track cumulative exposure in a persistent store.

This is noted as a follow-up for POCs requiring formal exposure audits.

### What good looks like

- `AP_EVAL_FORBID_HOLDOUT=1` is set for all tuning commands.
- Holdout is evaluated only for gate decisions, not iterative development.
- Any fix informed by holdout results is documented.

---

## 13. Sign-off Record and Starting the Next POC

**Purpose:** Produce the final acceptance report and prepare for handover.

### Sign-off record

Linux / macOS:
```bash
make acceptance
```

Windows PowerShell:
```powershell
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe evals/acceptance.py
```

Output: `evals/reports/acceptance.json`

The JSON report includes:
- `overall`: pass/fail/inconclusive
- `criteria`: per-criterion verdicts with rates, CIs, and thresholds
- `stop_rule`: what to do on failure
- `note`: explanation of synthetic holdout context

### Starting the next POC from the template

Linux / macOS:
```bash
make new-poc NAME=new-domain-name
```

Windows PowerShell:
```powershell
.\scripts\new-poc.ps1 -Name new-domain-name
```

This scaffolds a new domain adapter under `src/app/domains/` and creates placeholder datasets. See `docs/new-poc.md` for full instructions.

### What good looks like

- `acceptance.json` shows `overall: pass` with all criteria meeting thresholds.
- Handover pack includes: acceptance report, eval reports, cost sheet, known limitations, and operations guide.

---

## Appendix: POC-Specific Details

See `docs/RUNBOOK-APPENDIX.md` for this POC's specific:
- Langfuse project URLs and dashboard IDs
- Dataset case counts and tag distribution
- Metric and gate names
- Custom runbook steps

---

## Related Documentation

- [POC best practice](poc-best-practice.md) — delivery standard
- [Statistics guide](statistics-guide.md) — plain-English statistics
- [Eval statistics](eval-stats.md) — technical reference
- [Acceptance criteria](acceptance-criteria.md) — gate configuration
- [Debug from trace](debug-from-trace.md) — worked failure examples
- [Secrets and Proton Pass](secrets.md) — key management
- [Dashboards](dashboards.md) — dashboard configuration
- [Masking](masking.md) — data masking
