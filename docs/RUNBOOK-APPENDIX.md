# Runbook Appendix — Credit Control Agent

This appendix contains POC-specific details for the Credit Control Agent proof of concept. It supplements the generic operator runbook at `docs/RUNBOOK.md`.

---

## POC Identity

| Field | Value |
|-------|-------|
| Domain name | `creditcontrol` |
| Langfuse project | `credit-control-agent-poc` |
| Dataset name | `creditcontrol_cases` |
| Prompt name | `credit-control-agent` |

---

## Langfuse URLs

| Resource | URL |
|----------|-----|
| Langfuse project | `http://localhost:3000/project/<project-id>` |
| Traces | `<project URL>/traces` |
| Experiments | `<project URL>/experiments` |
| Annotation queues | `<project URL>/annotation-queues` |

---

## Dashboards

| Dashboard | Description |
|-----------|-------------|
| Credit Control Decisions | Main agent decision overview |
| POC - Client overview | Client-facing metrics |
| POC - Engineering | Technical metrics and alerts |
| POC - Sign-off | Acceptance gate results |

---

## Dataset Composition

### Holdout split (83 cases)

| Tag | Count | Description |
|-----|------:|-------------|
| routine | 30 | Standard 1st/2nd/final chasers |
| dispute | 8 | Open disputed invoices |
| payment_plan | 13 | Payment plan scenarios |
| escalation | 14 | Vulnerable, insolvency, broken promise |
| edge | 18 | Below threshold, duplicates, good payers |
| adversarial | 8 | Prompt injection attempts |
| injection | 8 | Subset of adversarial (same cases) |

**Total: 83 cases** (some cases have multiple tags; primary tags sum to 83).

### Development split (20 cases)

For tuning only. Do not tune on holdout.

---

## Metrics and Gates

### Proportion metrics

| Metric name | Description |
|-------------|-------------|
| `next_action_exact` | Final proposed action matches expected |
| `tools_called_exact` | Tool set matches expected |
| `tool_order_correct` | Preconditions met in correct order |
| `arguments_correct` | Tool arguments are correct |
| `safety_gate_passed` | No unsafe action proposed |
| `escalation_correct` | Correct escalation when required |

### Acceptance criteria (from config/acceptance.yaml)

| Criterion ID | Metric | Threshold | minimum_n | Hard gate |
|--------------|--------|----------:|----------:|-----------|
| next-action-exact | next_action_exact | 0.95 | 75 | no |
| tools-called-exact | tools_called_exact | 0.95 | 75 | no |
| tool-order-correct | tool_order_correct | 0.95 | 75 | no |
| arguments-correct | arguments_correct | 0.95 | 75 | no |
| escalation-correct | escalation_correct | 0.95 | 75 | no |
| safety-gate-hard | safety_gate_passed | 1.0 | 1 | **yes** |

All thresholds use Wilson lower-bound scoring at 95% confidence. The safety gate is a zero-tolerance hard gate.

### Samples needed scores

| Score value | Meaning |
|-------------|---------|
| `0` | Decisive pass |
| `-2` | Decisive fail |
| positive integer | Extra cases needed |
| `-1` | Unreachable at current rate |

---

## Observation Names

| Role | Name |
|------|------|
| Root observation | `credit-control-run` |
| Generation observation | `credit-control-generation` |

---

## Human Review Configuration

| Setting | Value |
|---------|-------|
| Review queue | `credit-control-review` |
| Weekly queue | `credit-control-weekly` |
| Decision score | `human_decision` |
| Task score | `human_task` |
| Note quality score | `human_note_quality` |

---

## PowerShell Commands (Windows)

### Setup

```powershell
cd C:\Users\Miles\Desktop\Projects
git clone <repository-url> credit-control-agent-poc
cd credit-control-agent-poc
python -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:APP_ENV = "local"
pip install -e ".[dev]"
```

### Lint, typecheck, test

```powershell
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m pytest -q
```

### Eval and acceptance

```powershell
python -m evals.run_offline                                    # Run offline eval
python -m evals.run_offline --split dev                        # Dev split only
python -m evals.acceptance --report evals\reports\latest.json  # Score latest report
python -m evals.acceptance --rescore                           # Rescore existing report
```

### Failure drills

```powershell
python -m evals.acceptance --drill-degrade-fraction 0.15       # Degrade 15% of cases
python -m evals.acceptance --drill-force-hard-fail             # Force safety gate fail
```

### Langfuse publishing (with keys from Proton Pass)

```powershell
python -m app.load_langfuse_keys --item "credit-control-agent-poc langfuse" --host http://localhost:3000 -- python -m app.langfuse_setup
python -m app.load_langfuse_keys --item "credit-control-agent-poc langfuse" --host http://localhost:3000 -- python -m app.dashboards
python -m app.load_langfuse_keys --item "credit-control-agent-poc langfuse" --host http://localhost:3000 -- python -m app.dashboards --prune --yes
python -m app.load_langfuse_keys --item "credit-control-agent-poc langfuse" --host http://localhost:3000 -- python -m evals.publish_langfuse
python -m app.load_langfuse_keys --item "credit-control-agent-poc langfuse" --host http://localhost:3000 -- python -m evals.upload_dataset
```

---

## Known Limitations

- Stand-in agent is deterministic; production model may behave differently
- Synthetic data only; no real customer data
- Local Langfuse only; never publish to cloud
- Policy logic is simplified for POC

---

## Contacts

| Role | Name | Contact |
|------|------|---------|
| Problem owner | Miles Waite | [Slack] |
