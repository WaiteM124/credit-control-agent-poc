# Start a new proof of concept

This kit keeps tracing, evals, review, dashboards and acceptance in a reusable core. The invoice workflow is the worked example. A new POC adds a domain adapter and config. It does not copy the invoice checks.

## Steps

1. Copy this repository. Keep it private. The invoice example, invoice datasets and invoice tests stay until the new adapter is scoring. Later cleanup may remove `src/app/invoice/`, `data/invoices/`, `evals/datasets/dev`, `evals/datasets/holdout` and invoice-only tests. Do not delete them before the new domain can run `make eval`.
2. Scaffold the new domain:

```bash
make new-poc NAME=claims
```

On Windows:

```powershell
.\scripts\new-poc.ps1 -Name claims
```

The command writes:

- `src/app/domains/claims/adapter.py`, which refuses to score until `run_case` is implemented
- empty labelled files `evals/datasets/claims/dev/claims_cases.jsonl` and `evals/datasets/claims/holdout/claims_cases.jsonl`. Empty files will not score until labelled cases exist.
- prompt fallbacks `prompts/claims.v1.txt` and `prompts/claims.v2.txt`
- dashboard labels `config/dashboards.claims.json`, including the required overview name and `POC - Client overview` / `POC - Engineering`
- acceptance template `config/acceptance.claims.yaml` with threshold `0.9`. A threshold of `1.0` cannot pass a Wilson gate on a finite sample.
- domain names `config/domain.claims.yaml`, including `langfuse_project_name`

It does not copy invoice checks, invoice metric names, or invoice observation names.

3. Point the active domain at the new files by replacing `config/domain.yaml` with the scaffolded `config/domain.claims.yaml` contents, or by copying that file over `config/domain.yaml`. Create a dedicated Langfuse project with that `langfuse_project_name`. Do not reuse another POC's project.
4. Implement `run_case` so it returns the predicted fields named in the domain metrics. Keep one trace per request. Put observation names in the domain config. `python -m app` dispatches through the active adapter. Add any new personal-data field names to `app.tracing.masking`.
5. Add labelled development and holdout cases. Each case needs `expected.decision`. Split them with `make split-dataset INPUT=path/to/cases.jsonl`, which uses the same rule as the invoice fixture: within each expected decision, sort by id, and put a case in the holdout when its index modulo 3 is 0. Keep the holdout locked. Tuning and inspection use the development split with `AP_EVAL_FORBID_HOLDOUT=1`. Aim for at least 20 cases for each safety or review edge tag, with a stratified holdout share of each tag.
6. Replace the prompt text. Keep a local fallback file for the prompt name in the domain config. `make prompt-sync` reads `prompt_name` from that config.
7. Point `config/models.yaml` at the models the POC actually uses. Staging and production ids must be dated versions. Keep the labelled offline model for CI only if the new adapter still has an offline stand-in. Offline scores are not real model quality.
8. Edit the dashboard JSON so widgets filter on the new observation and score names.
9. Write the client acceptance contract into the acceptance YAML before tuning. See [acceptance-criteria.md](acceptance-criteria.md).
10. Run `make eval-dev` while inspecting failures. Run `make eval` only on the holdout. Set `evals/baseline.json` from the measured holdout scores and Wilson intervals. Do not present those scores as real model quality, and do not treat a synthetic set as client gold. After `make new-poc`, replace the committed invoice baseline before the first holdout gate.
11. Update `docs/threat-model.md`, `AGENTS.md` and the README. For a new repository, load Langfuse keys from a Proton Pass Login item with `pass-cli`. See [secrets.md](secrets.md).
12. Langfuse is optional for the first scoring loop. When you start it, create the dedicated project first, then run `make preflight`, `make prompt-sync`, `make langfuse-setup`, `make dashboards`, `make dataset-upload` and `make eval-publish`.

## What stays generic

- Tracing, masking, secrets, CI, Wilson intervals and McNemar comparison
- Dev/holdout loading and the holdout guard
- Dashboard provisioning from the JSON named in the domain config
- Acceptance verdicts from the YAML named in the domain config

## What the invoice example still owns

- `src/app/invoice/` and the invoice checks
- Invoice dataset fields `cost_code`, `decision` and `policy_ids`
- The local review queue payload, which still stores the invoice record
- The example judge prompt, which still asks about an invoice cost-code rationale

Until those example pieces are replaced, a new domain can reuse the core commands only after its adapter returns the predicted fields named in its own config.

## Fail closed

Only deterministic checks may authorise an automatic approval. Model self-reported confidence may send a case to review. It cannot approve on its own.
