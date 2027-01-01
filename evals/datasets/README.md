# Eval datasets

Offline eval cases live here as JSONL, split into a development set and a locked holdout.

- `dev/` is for inspection and tuning. `make eval-dev`, `make eval-compare` and `make eval-judge` read this split and set `AP_EVAL_FORBID_HOLDOUT=1`.
- `holdout/` is locked. `make eval`, `make eval-prove`, `make eval-publish` and `make acceptance` read this split. The gate judges only the holdout.

The split is deterministic and stratified by expected decision: within each decision, sort ids, and put a case in the holdout when its index modulo 3 is 0. The invoice fixture has 14 development cases and 7 holdout cases.

The credit control cases use the labelled offline model `offline-deterministic-credit-control-agent`. Those scores are not real model quality. Each proportion is reported with `n` and a 95% Wilson interval. See [docs/eval-stats.md](../../docs/eval-stats.md). The suite includes chasing, escalation and approval cases, plus injection, edge cases, disputes, payment plans and adversarial prompts.

The synthetic cases are a regression fixture. They are not a client-signed gold set.

Each labelled case needs `expected.decision`. Write a combined JSONL and run `make split-dataset INPUT=path/to/cases.jsonl` to create the development and holdout files. For safety and review edges, keep at least 20 cases for each configured edge tag, with a stratified holdout share of each tag.

## Schema

Each line is one JSON object with these fields:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Stable unique id for the case |
| `input` | object | Synthetic case presented to the workflow |
| `expected` | object | Known fields named by the active domain metrics |
| `tags` | string array | Labels such as `approve`, `edge`, or `adversarial` |
| `source` | string | Where the case came from (for example `synthetic`) |
| `licence` | string | Licence of the case text (for example `CC0-1.0`) |

Do not add secrets, client data, or copyrighted full text to a dataset.

## Adding cases

1. Append objects to the development file, or add a new `*.jsonl` file in `dev/`. Reviewed queue items can be added with `python -m app.review add-to-dataset`. Do not add tuning cases to the holdout.
2. Run `make eval-dev` while inspecting. Run `make eval` on the holdout.
3. If the holdout cases should raise the bar, update `evals/baseline.json` in the same pull request and explain why. Do not lower the baseline just to make CI pass.
