# AGENTS.md — contributor & agent guide

Single source of truth for humans and AI agents (including Cursor) working in this repository.

**Product:** A tool-using credit control agent POC for UK accounts receivable at a facilities services business. The agent reasons over tools to propose the next credit control action for overdue accounts. All consequential actions require human approval. The model suggests, the architecture decides.

**Owner:** Miles Waite

**This repository is private.** Do not change its visibility, and do not treat commits as public. Still never commit secrets, client data, or real customer information.

---

## Non-negotiable principles

1. **Every change goes through a pull request.** Do not commit or push straight to the default branch (`main`), including from a local machine. Open a branch, open a PR, and wait for CI to go green.
2. **No secrets.** Never commit secrets, API keys, tokens, private keys, or real cloud account IDs. Existing keys such as `LANGFUSE_*` and `LLM_API_KEY` stay in environment variables and `.env`.
3. **Never invent metrics or results.** Report only what was actually run and measured. Do not fabricate latency, cost, quality scores, or eval numbers.
4. **Never use client code or data.** Do not copy, ingest, or train on client material, and do not name client systems or projects in this repository.
5. **Tests are the spec.** Write tests first or alongside the code. Do not delete, skip, or weaken tests or eval baselines solely to make CI pass.
6. **Fail closed.** Security gates default to denied when configuration is missing. The safety gate has ZERO TOLERANCE for unsafe actions.
7. **Miles merges.** Agents do not merge pull requests, create releases, or dispatch privileged workflows without his go-ahead.

---

## Repository layout

| Path | Role |
|---|---|
| `src/app/creditcontrol/` | Credit control agent workflow: tools, agent, safety, pipeline |
| `src/app/tracing/` | Reusable Langfuse tracing kit: masking, fail-safe client, typed observations |
| `src/app/domains/` | Domain-adapter interface and the credit control adapter |
| `src/app/` | Settings, observability, prompts, review queue, Langfuse setup, retention |
| `tests/` | Unit and other automated tests (`pytest`) |
| `evals/` | Offline eval harness, holdout baseline, compare, judge, acceptance, Langfuse publish |
| `evals/datasets/dev/` | Development cases for inspection and tuning |
| `evals/datasets/holdout/` | Locked holdout cases used by the eval gate |
| `config/models.yaml` | Model ids, temperature, and max tokens per environment |
| `config/domain.yaml` | Active domain adapter, metric names, queues, observation names |
| `config/acceptance.yaml` | Acceptance metric, threshold, minimum `n`, holdout and stop rule |
| `config/dashboards.v1.json` | Versioned Langfuse dashboard widgets |
| `prompts/` | Versioned prompt files (`{name}.v{N}.txt`) |
| `data/customers/` | Synthetic customer data (UK, GBP) |
| `data/policies/` | Synthetic credit control policies |
| `deploy/langfuse/` | Pinned Docker Compose stack for local self-hosted Langfuse |
| `docs/` | Guides, masking notes, dashboards |
| `.cursor/rules/` | Cursor rules |
| `.github/workflows/` | lint-and-test, eval-gate |

Stack: **Python 3.12+**, Langfuse Python SDK 5.4.0, self-hosted Langfuse 4.107.0.

---

## How to run and test

```bash
python -m venv .venv
source .venv/bin/activate
cp .env.example .env # then set APP_ENV=local; never commit .env
pip install -e ".[dev]"

# Lint and test
python -m ruff check .
python -m mypy src
python -m pytest -q

# Evals
PYTHONPATH=. python evals/run_offline.py
PYTHONPATH=. python evals/run_offline.py --split dev
PYTHONPATH=. python evals/acceptance.py
```

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:APP_ENV = "local"
pip install -e ".[dev]"

python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m pytest -q

$env:PYTHONPATH = "."
python evals/run_offline.py
python evals/run_offline.py --split dev
python evals/acceptance.py
```

Local Langfuse:

```bash
make langfuse-up
# export LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY from deploy/langfuse/.env
make langfuse-setup
make dashboards
make eval-publish
```

---

## Engineering standards

- Typed code. Type hints on public functions and methods.
- Small, focused PRs. One concern per PR; clear title and description.
- Do not log secret values. The observability helper redacts known secrets and personal data.
- Mask personal and bank details before trace data leaves the process.
- Docs track behaviour. Update the README, RUNBOOK-APPENDIX, and CHANGELOG when behaviour changes.
- When a Cursor rule and this file conflict, **this file wins**.

### Definition of done

- [ ] Principles above respected (PR flow, no secrets, honest metrics, no client material, fail closed)
- [ ] Tests added or updated; existing tests and eval baselines not weakened
- [ ] Lint, typecheck, and test pass
- [ ] Docs and CHANGELOG updated if behaviour or workflow changed

---

## Workflow for agents

1. **Read before writing.** Inspect the real layout, neighbouring tests, this file. Match existing patterns.
2. **Plan large changes.** For multi-file or cross-cutting work, outline the approach, files touched, and risks before coding.
3. **Do not weaken tests or eval baselines** solely to make CI pass.
4. **State assumptions in the PR.** Call out environment expectations, concurrent work, and follow-ups.
5. **Do not merge or tag a release** without Miles's go-ahead.
6. **Cursor rules.** Follow `.cursor/rules/*.mdc`. When in conflict, this file wins.

---

## Related docs

- [README.md](README.md) — how to use this POC
- [RUNBOOK-APPENDIX.md](RUNBOOK-APPENDIX.md) — operational runbook
- [CHANGELOG.md](CHANGELOG.md) — notable changes
- [docs/poc-best-practice.md](docs/poc-best-practice.md) — POC delivery standard
- [CONTRIBUTING.md](CONTRIBUTING.md) — branch naming, PR flow, and local checks
