# Data retention

This note records what the kit stores, where it lives, and how long it is kept. It is an operating procedure for UK GDPR handling of traces and eval exports. It is not legal advice.

## What is stored where

| Store | What it holds | Where |
|---|---|---|
| Langfuse project | Traces, observations, scores, prompts, datasets and experiment metadata | Local Compose stack, or the client's Azure Langfuse after Helm install |
| Postgres | Langfuse application data and, on Azure, Flexible Server backups | Local Compose Postgres, or Azure Postgres |
| Annotation export | Reviewer labels and judge agreement written by `make annotation-export` | `var/annotation_agreement.json` by default |
| Review queue | Local review rows, including the invoice payload | `var/review_queue.jsonl` |
| Eval reports | Holdout and development reports, acceptance output, compare output | `evals/reports/` |
| Labelled datasets | Synthetic JSONL cases | `evals/datasets/dev/` and `evals/datasets/holdout/` |

Do not put client invoices, names or secrets in these stores. The synthetic invoice cases are a regression fixture, not client gold.

## Retention periods

`config/retention.yaml` sets the kit periods:

| Environment | Langfuse project retention | Export files |
|---|---:|---:|
| local | 30 days | 30 days |
| staging | 30 days | 30 days |
| production | 30 days | 30 days |

These figures are the kit defaults. A client engagement can set a different period in that file and in the matching Langfuse or Azure setting. Do not invent a period that was not configured.

## Local Compose

Langfuse 4.107 accepts `LANGFUSE_INIT_PROJECT_RETENTION` for the project created at startup. The value is a number of days, with a minimum of 3. `deploy/langfuse/docker-compose.yml` defaults that variable to 30. `scripts/langfuse_up.sh` writes `LANGFUSE_INIT_PROJECT_RETENTION=30` into the gitignored `deploy/langfuse/.env` on first start.

Langfuse documents project data retention as an Enterprise feature on self-hosted instances. Without an Enterprise licence, automatic deletion through that project setting is not available. The init variable still records the intended period. Without Enterprise, expire old traces with ClickHouse TTLs and a blob-storage lifecycle rule, as Langfuse documents. Dataset items are not deleted by project retention.

## Azure

`infra/terraform/variables.tf` sets `retention_days` to 30 by default. That value is used for Postgres backup retention. After a future Helm install, set `LANGFUSE_INIT_PROJECT_RETENTION` to the same `retention_days`. This repository validates Terraform only. It does not apply it.

The same Enterprise caveat applies to a self-hosted Azure Langfuse.

## Annotation and eval exports

`make purge-exports` deletes files under `evals/reports/` and `var/` whose modification time is older than the configured export period. Pass a different period with:

```bash
python -m app.purge_exports --days 30
```

On Windows:

```powershell
.\scripts\purge-exports.ps1
.\scripts\purge-exports.ps1 -Days 30
```

The command prints the deleted paths. It does not delete Langfuse traces, dataset files, or git history.

## What retention does not do

- It does not delete labelled dataset files in git.
- It does not delete Langfuse dataset items.
- It does not replace masking. See [masking.md](masking.md).
- It does not make a synthetic fixture into a client gold set.
