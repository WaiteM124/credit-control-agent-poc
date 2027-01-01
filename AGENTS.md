# AGENTS.md — contributor & agent guide

Single source of truth for humans and AI agents (including Cursor) working in this repository.

**Product:** A reusable Langfuse starter kit for finance proofs of concept. Miles copies this repository, keeps the tracing, prompt, eval, review and deployment kit, and swaps in the next project's workflow and synthetic test data. Failed runs must be diagnosable from a trace, and quality claims must be backed by evals.

**Owner:** Miles Waite

**This repository is private.** Do not change its visibility, and do not treat commits as public. Still never commit secrets, client data, or real invoices.

---

## Non-negotiable principles

1. **Every change goes through a pull request.** Do not commit or push straight to the default branch (`main`), including from a local machine. Open a branch, open a PR, and wait for CI to go green. The only exception is the initial commit that created a brand-new empty repository (see [ADR-001](docs/decisions/ADR-001-use-ai-project-template.md)).
2. **No secrets.** Never commit secrets, API keys, tokens, private keys, or real cloud account IDs. Existing keys such as `LANGFUSE_*` and `LLM_API_KEY` stay in environment variables and `.env`. From 30 December 2026, any **new** API key or secret goes in Proton Pass and is loaded at runtime with `pass-cli`, using `pass://<vault-identifier>/<item-identifier>/<field-name>` references in gitignored `.env.pass`. Do not migrate the existing keys. See [docs/secrets.md](docs/secrets.md). If a secret is found, remove it from git history and tell the owner which keys to rotate.
3. **Never invent metrics or results.** Report only what was actually run and measured. Do not fabricate latency, cost, quality scores, or eval numbers. The request log field `cost_usd` is only for a measured value. Offline scores from `offline-deterministic-invoice-coder` are not real model quality.
4. **Never use client code or data.** Do not copy, ingest, or train on client material, and do not name client systems or projects in this repository.
5. **Tests are the spec.** Write tests first or alongside the code. Do not delete, skip, or weaken tests or eval baselines solely to make CI pass.
6. **Fail closed.** Security gates default to denied when configuration is missing. The process refuses to start if `APP_ENV` is unset, or if `LLM_API_KEY` is unset when `APP_ENV` is staging or production. Only deterministic checks may authorise invoice approval.
7. **Miles merges.** Agents do not merge pull requests, create releases, or dispatch privileged workflows without his go-ahead.

---

## Repository layout

| Path | Role |
|---|---|
| `src/app/tracing/` | Reusable Langfuse tracing kit: masking, fail-safe client, typed observations |
| `src/app/invoice/` | Sample invoice workflow: retrieve, suggest, check, approve or review |
| `src/app/domains/` | Domain-adapter interface and the invoice example adapter |
| `src/app/` | Settings, observability, prompts, review queue, Langfuse setup, retention |
| `tests/` | Unit and other automated tests (`pytest`) |
| `evals/` | Offline eval harness, holdout baseline, compare, judge, acceptance, Langfuse publish |
| `evals/datasets/dev/` | Development cases for inspection and tuning |
| `evals/datasets/holdout/` | Locked holdout cases used by the eval gate |
| `config/models.yaml` | Model ids, temperature, and max tokens per environment (loaded by code) |
| `config/domain.yaml` | Active domain adapter, metric names, queues, observation names and dashboard path |
| `config/acceptance.yaml` | Acceptance metric, threshold, minimum `n`, holdout and stop rule |
| `config/retention.yaml` | Langfuse and export retention periods per environment |
| `config/dashboards.v1.json` | Versioned Langfuse dashboard widgets provisioned by `make dashboards` |
| `prompts/` | Versioned prompt files (`{name}.v{N}.txt`) |
| `data/` | Synthetic policies and invoices only |
| `deploy/langfuse/` | Pinned Docker Compose stack for local self-hosted Langfuse |
| `infra/terraform/` | Azure UK South platform for private Langfuse (validate only) |
| `docs/` | Guides, masking notes, dashboards, ADRs, threat model |
| `.cursor/rules/` | Cursor rules that summarise this file for scoped globs |
| `.github/workflows/` | lint-and-test, eval-gate, CodeQL, pip-audit, Terraform (path-filtered), and release |

Stack: **Python 3.12+**, Langfuse Python SDK 5.4.0, self-hosted Langfuse 4.107.0.

---

## How to run and test

```bash
python -m venv .venv
source .venv/bin/activate
cp .env.example .env   # then set APP_ENV=local; never commit .env
make install

make lint
make typecheck
make test
make eval
make eval-dev
make eval-model
make eval-prove
make acceptance
make preflight
make run
```

Local Langfuse:

```bash
make langfuse-up
# export LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY from deploy/langfuse/.env
make prompt-sync
make langfuse-setup
make eval-publish
```

`make docker-build` builds the multi-stage image when Docker is available. For Terraform, run `terraform fmt -check`, `terraform init -backend=false` and `terraform validate` in `infra/terraform/`. Do not apply.

---

## Engineering standards

- Typed code. Type hints on public functions and methods.
- Small, focused PRs. One concern per PR; clear title and description; state assumptions and out-of-scope items.
- Pin versions for production-bound work. Do not silently bump models or critical dependencies in a feature PR. Change model ids in `config/models.yaml`, not in hardcoded Python strings.
- Do not log secret values. The observability helper redacts known secrets and personal data. Langfuse tracing no-ops when keys are absent and never breaks the app.
- Mask personal and bank details before trace data leaves the process. `MASK_BEFORE_MODEL` defaults to on. See `docs/masking.md` for limits.
- Staging and production model ids in `config/models.yaml` must be dated versions. Bare aliases fail validation outside local.
- Tune on the development split only. The eval gate judges the locked holdout.
- Docs track behaviour. Update the README, ADRs, CHANGELOG, and this file when behaviour, contracts, or run instructions change.
- When a Cursor rule and this file conflict, **this file wins**.

### Definition of done

- [ ] Principles above respected (PR flow, no secrets, honest metrics, no client material, fail closed)
- [ ] Tests added or updated; existing tests and eval baselines not weakened
- [ ] `make lint`, `make typecheck`, `make test`, and `make eval` pass
- [ ] Docs and CHANGELOG updated if behaviour or workflow changed

---

## Workflow for agents

Follow [docs/poc-best-practice.md](docs/poc-best-practice.md) on every proof of concept. That file is the delivery standard for tracing, evals, debugging, human review, and handover.

1. **Read before writing.** Inspect the real layout, ADRs, neighbouring tests, this file, and `docs/poc-best-practice.md`. Match existing patterns.
2. **Plan large changes.** For multi-file or cross-cutting work, outline the approach, files touched, and risks before coding. Keep scope to the assigned task.
3. **Do not weaken tests or eval baselines** solely to make CI pass.
4. **State assumptions in the PR.** Call out environment expectations, concurrent work, and follow-ups.
5. **Do not merge or tag a release** without Miles's go-ahead.
6. **Cursor rules.** Follow `.cursor/rules/*.mdc`. When in conflict, this file wins.

---

## Related docs

- [CONTRIBUTING.md](CONTRIBUTING.md) — branch naming, PR flow, and local checks
- [README.md](README.md) — how to use this kit
- [CHANGELOG.md](CHANGELOG.md) — notable changes
- [docs/poc-best-practice.md](docs/poc-best-practice.md) — POC delivery standard for tracing, evals, debugging, and handover
- [docs/statistics-guide.md](docs/statistics-guide.md) — plain-English statistics guide for stakeholders
- [docs/eval-stats.md](docs/eval-stats.md) — Wilson intervals, paired comparison, and sample-size planning (technical reference)
- [docs/gap-review.md](docs/gap-review.md) — audit of remaining POC delivery gaps
- [docs/plug-in-poc.md](docs/plug-in-poc.md) — plug in a new proof of concept
- [docs/new-poc.md](docs/new-poc.md) — scaffold a new domain from the template
- [docs/acceptance-criteria.md](docs/acceptance-criteria.md) — holdout acceptance verdicts
- [docs/data-retention.md](docs/data-retention.md) — what is stored, where, and for how long
- [docs/debug-from-trace.md](docs/debug-from-trace.md) — debug a failed run from its trace
- [docs/demo-script.md](docs/demo-script.md) — five-minute demo
- [docs/masking.md](docs/masking.md) — what masking covers and cannot guarantee
- [docs/secrets.md](docs/secrets.md) — Proton Pass for new secrets; existing `.env` keys stay
- [docs/dashboards.md](docs/dashboards.md) — review queue and dashboards
- [docs/costs.md](docs/costs.md) — sourced sterling list prices
- [docs/decisions/](docs/decisions/) — architecture decision records
- [docs/threat-model.md](docs/threat-model.md) — threat model
- [SECURITY.md](SECURITY.md) — how to report vulnerabilities
