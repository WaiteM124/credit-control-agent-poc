# Langfuse starter kit

A reusable Langfuse kit for finance proofs of concept. Copy this repository, keep tracing, prompts, evals, review and deployment, and swap in the next project's workflow and synthetic test data.

This repository is private.

## What the sample does

The sample takes a synthetic invoice, retrieves policy text, suggests a cost code with a model, runs deterministic rule checks, then approves or routes to a person. Only the deterministic checks may authorise approval. Missing, stale or conflicting evidence, a vague description, a weak retrieval margin, a mismatched cost code, an inconsistent rationale, model errors and low confidence fail closed to human review. A high self-reported confidence is not sufficient to approve.

The default model is `offline-deterministic-invoice-coder`. It is a labelled stand-in for tests and CI. Its scores are not real model quality. Set `LLM_PROVIDER` to `openai`, `azure_openai` or `local` for a real provider.

## Quick start

Unix:

```bash
python -m venv .venv
source .venv/bin/activate
cp .env.example .env   # APP_ENV=local; never commit .env
make install
make lint && make typecheck && make test && make eval
make run
```

Windows PowerShell, without `make`:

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
python -m app --invoice data/invoices/inv-1001-software.json
```

`make run` uses the labelled offline model unless `.env` or the shell sets another `LLM_PROVIDER`. Existing starter keys may stay in `.env`. A new repository should load Langfuse keys from a Proton Pass Login item; see [Secrets and Proton Pass](docs/secrets.md).

Local Langfuse, with throwaway credentials:

```bash
make langfuse-up
set -a
source deploy/langfuse/.env
set +a
export LANGFUSE_PUBLIC_KEY="$LANGFUSE_INIT_PROJECT_PUBLIC_KEY"
export LANGFUSE_SECRET_KEY="$LANGFUSE_INIT_PROJECT_SECRET_KEY"
export LANGFUSE_BASE_URL=http://localhost:3000
make prompt-sync
make langfuse-setup
make dashboards
python -m app --invoice data/invoices/inv-1001-software.json
make eval-publish
```

Open `http://localhost:3000`. The local user email and password are in `deploy/langfuse/.env`. Do not commit that file.

## Guides

- [POC best practice](docs/poc-best-practice.md)
- [Statistics guide for stakeholders](docs/statistics-guide.md) — plain-English guide for non-statisticians
- [Eval statistics](docs/eval-stats.md) — technical reference
- [Gap review](docs/gap-review.md), including what is reusable beyond the invoice example
- [Plug in a new proof of concept](docs/plug-in-poc.md)
- [Start a new proof of concept](docs/new-poc.md)
- [Acceptance criteria](docs/acceptance-criteria.md)
- [Data retention](docs/data-retention.md)
- [Debug from a trace](docs/debug-from-trace.md)

## Find bad traces fast

After a run, open the Langfuse trace list. Filter by observation level `WARNING` to see weak retrieval, failed checks, and review-routed roots. Filter by score `retrieval_relevant` equal to `false` to isolate retrieval below `RETRIEVAL_MIN_SCORE` (default `0.1`). Add a dashboard widget for average `retrieval_top_score` as described in [Debug from a trace](docs/debug-from-trace.md).
- [Five-minute demo](docs/demo-script.md)
- [Masking](docs/masking.md)
- [Dashboards and review queue](docs/dashboards.md)

On Windows, provision dashboards with `$env:LANGFUSE_BASE_URL = "http://localhost:3000"; .\scripts\dashboards.ps1`.
- [Annotate, annotation queues, and comments](docs/annotation.md)
- [Sterling costs](docs/costs.md)
- [Azure Terraform](infra/terraform/README.md)
- [Secrets and Proton Pass](docs/secrets.md)

## Quality gate

`make eval` scores the locked holdout for cost code, routing decision and retrieval against `evals/baseline.json`. Each proportion is reported with `n` and a 95% Wilson interval. The gate fails when a point estimate falls below the baseline, and warns when the interval spans that threshold. `make eval-dev` scores the development split for inspection and refuses to read the holdout. `make eval-prove` applies a worsened decision function in process only and expects the gate to fail. `make acceptance` judges the holdout against `config/acceptance.yaml` and returns pass, fail or inconclusive. CI needs no API keys. See [Eval statistics](docs/eval-stats.md) and [Acceptance criteria](docs/acceptance-criteria.md). The synthetic cases are a regression fixture, not client gold.

`make compare RUN_A=... RUN_B=...` compares two eval reports, or two prompt versions, on the shared case ids. When one run is a subset, it reports how many cases were shared and excluded. It counts fixed, broken, both-right and both-wrong cases and reports an exact McNemar verdict. On Windows use `.\scripts\compare.ps1 -RunA ... -RunB ...`. `make sample-size` prints the `n` needed for ±5, ±3 and ±2 points at p=0.9. `make sample-size` with a chosen `n` also prints the Wilson width for that `n`.

`make eval-model` scores the configured provider without forcing the labelled offline stand-in. Use `--provider`, `--split`, a stratified `--limit`, and `--model` or `LLM_MODEL`. Reports store per-case predictions and masked traces. An interrupted model eval writes a checkpoint and can resume without calling the model again for finished cases. `make eval-publish ARGS='--from-report evals/reports/model-holdout.json'` publishes that saved report, using the report's provider, model and run-name prefix, and reconstructs retrieval and generation observations from the stored traces. `make acceptance ARGS='--report evals/reports/model-holdout.json'` judges a saved holdout report. `make dataset-upload` uploads labelled cases without running an experiment. `make preflight` is a read-only check of project identity, model reachability, masking and datasets. Each POC needs its own Langfuse project named in `config/domain.yaml`.

`make eval-compare` runs prompt versions 1 and 2 side by side on the development split and reports cost code, decision, confidence and rationale. With the default offline stand-in the two versions score the same, because that stand-in ignores prompt wording. Set `LLM_PROVIDER=local` and a running local server to compare a real model. `make eval-judge` rates softer rationale quality on the development split and compares it with the synthetic human ratings in `evals/human_ratings.json`.

A local CPU model can be served with an OpenAI-compatible endpoint. `LLM_PROVIDER=local` requires `LLM_BASE_URL`. If the URL is unset, the process fails and does not call OpenAI or any other cloud API. For Ollama use `LLM_BASE_URL=http://127.0.0.1:11434/v1`. Choose the served model with `--model` or `LLM_MODEL` without editing `config/models.yaml`. Set `LLM_TIMEOUT_SECONDS=120` for a CPU 7-8B model. Optional labelled example prices can be set with `LOCAL_EXAMPLE_PRICE_GBP_PER_1K_INPUT` and `LOCAL_EXAMPLE_PRICE_GBP_PER_1K_OUTPUT`. Those figures are not a vendor tariff.

As a measured example, a later facilities dry run scored 167 tickets with llama3.1 8B on a CPU-only Windows PC in about 57 minutes, roughly 20 seconds per ticket. That figure is an example from that run, not a promise for this invoice sample or for another machine.

```bash
export APP_ENV=local
export LLM_PROVIDER=local
export LLM_BASE_URL=http://127.0.0.1:11434/v1
export LLM_MODEL=llama3.1
export LLM_TIMEOUT_SECONDS=120
make eval-model ARGS='--provider local --model llama3.1 --split holdout'
make eval-publish ARGS='--from-report evals/reports/model-holdout.json'
```

Windows PowerShell:

```powershell
$env:APP_ENV = "local"
$env:LLM_PROVIDER = "local"
$env:LLM_BASE_URL = "http://127.0.0.1:11434/v1"
$env:LLM_MODEL = "llama3.1"
$env:LLM_TIMEOUT_SECONDS = "120"
.\scripts\eval-model.ps1 -Provider local -Model llama3.1 -Split holdout
.\scripts\eval-publish.ps1 -FromReport evals\reports\model-holdout.json
.\scripts\preflight.ps1
```

## Deployment

- Local: `deploy/langfuse/docker-compose.yml`, Langfuse 4.107.0. Compose defaults `LANGFUSE_INIT_PROJECT_RETENTION` to 30 days. See [Data retention](docs/data-retention.md).
- Client Azure: `infra/terraform/`, UK South by default, Entra ID, Key Vault, managed identity, private networking options, retention. Validate only. Do not apply unless Miles asks.
- `make purge-exports` deletes annotation and eval exports older than the configured period. On Windows use `.\scripts\purge-exports.ps1`.
- `make new-poc NAME=...` scaffolds a new domain. On Windows use `.\scripts\new-poc.ps1 -Name ...`. See [Start a new proof of concept](docs/new-poc.md).

The unused AWS skeleton from the project template was removed. This kit is for a client's Azure tenant.

## Working rules

- Branch from `main`, open a pull request, and wait for CI. Do not push straight to `main`.
- Never commit secrets. Never invent metrics. Never use client code or data.
- New API keys and secrets go in Proton Pass and are loaded with `pass-cli`. Existing `.env` keys stay. See [docs/secrets.md](docs/secrets.md).
- Langfuse being down or unconfigured must never break the app.
- Miles merges.

## Licence

[MIT](LICENSE) © 2026 Miles Waite
