# Plug in a new proof of concept

This repository is a reusable Langfuse kit. Keep tracing, prompts, evals, review and deployment. Add a domain adapter and config. Do not copy the invoice checks into a new POC.

The step-by-step path is [new-poc.md](new-poc.md). Start with `make new-poc NAME=...`.

## What to keep

- `src/app/tracing/`
- Eval loading, the holdout guard, Wilson intervals and the acceptance command
- Prompt fallback, model config, dashboards provisioning, secrets and deployment

## What to replace

- The domain adapter and `config/domain.yaml`
- The labelled development and holdout datasets
- The prompt files named by the domain config
- Dashboard labels and the acceptance YAML
- `evals/baseline.json`, from measured holdout scores only

## Fail closed

Only deterministic checks may authorise an automatic approval. Missing, stale or conflicting evidence, a vague description, a weak retrieval margin, a mismatched cost code, an inconsistent rationale, model errors and low confidence must route to a person. Model self-reported confidence may send a case to review. It cannot approve on its own.
