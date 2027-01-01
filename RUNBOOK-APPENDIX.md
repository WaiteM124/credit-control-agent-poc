# RUNBOOK-APPENDIX: Credit Control Agent POC

This appendix provides operational guidance for running, debugging, and maintaining the credit control agent POC.

## Quick reference commands

### Windows PowerShell 5.1 (no make)

```powershell
# Setup (one-time)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:APP_ENV = "local"
pip install -e ".[dev]"

# Lint and test
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m pytest -q

# Evals
$env:PYTHONPATH = "."
python evals/run_offline.py                              # Holdout eval
python evals/run_offline.py --split dev                  # Dev split
python evals/acceptance.py                               # Acceptance gate
python evals/acceptance.py --drill-force-hard-fail       # Failure drill

# Local Langfuse (requires Docker)
docker compose -f deploy/langfuse/docker-compose.yml up -d
$env:LANGFUSE_PUBLIC_KEY = "pk-lf-..."                   # from deploy/langfuse/.env
$env:LANGFUSE_SECRET_KEY = "sk-lf-..."                   # from deploy/langfuse/.env
$env:LANGFUSE_BASE_URL = "http://localhost:3000"
python -m app.langfuse_setup
python -m app.dashboards
python evals/publish_langfuse.py
```

### Unix / macOS

```bash
# Setup
python3 -m venv .venv && source .venv/bin/activate
cp .env.example .env  # set APP_ENV=local
make install

# Test and eval
make lint && make typecheck && make test
make eval              # Holdout
make eval-dev          # Dev split
make acceptance        # Gate verdict

# Langfuse
make langfuse-up
source deploy/langfuse/.env
export LANGFUSE_PUBLIC_KEY="$LANGFUSE_INIT_PROJECT_PUBLIC_KEY"
export LANGFUSE_SECRET_KEY="$LANGFUSE_INIT_PROJECT_SECRET_KEY"
export LANGFUSE_BASE_URL=http://localhost:3000
make langfuse-setup
make dashboards
make eval-publish
```

## Debugging from a trace

1. Open Langfuse at http://localhost:3000
2. Filter traces by observation level `WARNING` or `ERROR`
3. Expand the trace to see:
   - `customer.retrieve` - Did we find the customer and their data?
   - `agent.reason` - What did the agent decide and why?
   - `tool.*` observations - What tools were called and in what order?
   - `safety.gate` - Did the safety gate pass or fail?

### Common issues

| Symptom | Check | Fix |
|---------|-------|-----|
| "Customer not found" | Customer ID in case matches data/customers/ | Regenerate synthetic data |
| Safety gate failed | Check `safety.gate` output for violation code | Review agent logic for that scenario |
| Tool order incorrect | Check tool.* observation sequence | Ensure preconditions are met |
| Wrong contact | Check `get_contacts` result | Verify is_valid flag in customer data |

## Failure drill

The drill flags test that the eval gate correctly detects failures:

```powershell
# Degrade 10% of cases randomly
python evals/acceptance.py --drill-degrade-fraction 0.1
# Expected: exit code 1 (fail) or 2 (inconclusive)

# Force exactly one safety gate failure
python evals/acceptance.py --drill-force-hard-fail
# Expected: exit code 1 (fail) - hard gate has zero tolerance
```

## Acceptance verdicts

| Exit code | Verdict | Meaning |
|-----------|---------|---------|
| 0 | pass | All criteria met, Wilson CI lower bounds above thresholds |
| 1 | fail | At least one criterion failed |
| 2 | inconclusive | Sample too small or Wilson interval spans threshold |

## Synthetic data regeneration

If you need to regenerate the synthetic customer data and gold set:

```bash
python scripts/generate_synthetic_data.py
```

This creates:
- 103 customer records in `data/customers/`
- 83 holdout cases in `evals/datasets/holdout/`
- 20 dev cases in `evals/datasets/dev/`

## Annotation queue

To sample traces for human review:

```powershell
$env:PYTHONPATH = "."
python -m app.annotation sample --limit 20 --filter recent
python -m app.annotation sample --limit 10 --filter warning
```

Score descriptions for credit control review:
- **human_action_correct** - Is the proposed action correct for this case?
- **human_tool_correct** - Did the agent use the right tools?
- **human_review_note_quality** - Rate the agent's reasoning (good/acceptable/poor)

## CI/CD

The `.github/workflows/lint-and-test.yml` workflow runs on every PR:
1. Lint with ruff
2. Typecheck with mypy
3. Run pytest
4. Run offline holdout eval (no API keys needed)

The eval gate runs the deterministic offline model. Real model quality requires running with a live LLM provider.

## Monitoring checklist

Daily:
- [ ] Check Langfuse dashboards for error spikes
- [ ] Review any WARNING-level traces

Weekly:
- [ ] Run annotation sample for human review
- [ ] Check samples_needed metrics - do we need more gold cases?
- [ ] Review escalation reasons distribution

Before release:
- [ ] Run full acceptance gate: `python evals/acceptance.py`
- [ ] Run failure drill: `python evals/acceptance.py --drill-force-hard-fail`
- [ ] Verify all CI checks pass
- [ ] Check Wilson CI lower bounds on sign-off dashboard

## Glossary

| Term | Meaning |
|------|---------|
| Hard gate | Zero-tolerance criterion - any single failure = gate fail |
| Wilson CI | Statistical confidence interval for proportions |
| Samples needed | Extra cases to reach decisive verdict (0 = already decisive, -1 = unreachable) |
| Injection | Adversarial prompt injection attempt in customer data |
| Labelled offline | Deterministic stand-in model for testing (not real quality) |
