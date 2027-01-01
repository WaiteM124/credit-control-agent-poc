# Secrets and Proton Pass

From 30 December 2026, any **new** API key or secret this project needs is stored in Proton Pass and loaded at runtime with `pass-cli`. Do not put those new values in `.env`.

Existing keys in this starter repository stay where they are. `LANGFUSE_*`, `LLM_API_KEY` and the other fields in `.env.example` continue to load from the process environment and `.env`. Do not migrate them.

A new repository copied from this kit should load Langfuse keys from Proton Pass instead of writing them into `.env`. Store a Login item whose title matches `langfuse_project_name`. Put the public key in the username field and the secret key in the password field:

```text
LANGFUSE_PUBLIC_KEY=pass://Personal/langfuse-poc-starter/username
LANGFUSE_SECRET_KEY=pass://Personal/langfuse-poc-starter/password
```

Load those keys without printing them:

```powershell
. .\scripts\load-langfuse-keys.ps1
.\scripts\load-langfuse-keys.ps1 -HostUrl http://localhost:3000 -Run python -m app.preflight
```

```bash
python -m app.load_langfuse_keys --print-refs
python -m app.load_langfuse_keys -- python -m app.preflight
```

The loader sets `LANGFUSE_HOST` to `http://localhost:3000` when neither `LANGFUSE_HOST` nor `LANGFUSE_BASE_URL` is set. Pass `--host` or `-HostUrl` to override.

Official reference syntax, from [Proton Pass secret references](https://developer.proton.me/pass-cli/reference/secret-references):

```text
pass://<vault-identifier>/<item-identifier>/<field-name>
```

All three parts are required. Miles's vault name is `Personal`.

## Add a new secret

1. Log in: `pass-cli login`, then `pass-cli info`.
2. Create an item in vault `Personal` for the new secret. A custom field is fine, for example `NEW_API_KEY`.
3. Copy `.env.pass.example` to `.env.pass`. That file is gitignored.
4. Add a reference, not the value:

```text
NEW_API_KEY=pass://Personal/langfuse-poc-starter/NEW_API_KEY
```

5. If the application must read the value, add a matching field to `src/app/settings.py` and `.env.example` with an empty placeholder. Settings reads the process environment, so `pass-cli run` needs no extra loader in application code.
6. If the new secret is required, leave the name in `.env.pass`. A missing, empty, or still-unresolved `pass://` value fails with a clear error.

## Run commands

`pass-cli run` resolves `pass://` references in the process environment and in `--env-file` files, then starts the command. See [the run command](https://protonpass.github.io/pass-cli/commands/contents/run/).

Windows PowerShell, from the repository root:

```powershell
pass-cli login
.\scripts\with-secrets.ps1 python -m app --invoice data/invoices/inv-1001-software.json
.\scripts\with-secrets.ps1 python -m app.prompt_sync
.\scripts\with-secrets.ps1 python -m app.langfuse_setup
.\scripts\dashboards.ps1
.\scripts\with-secrets.ps1 python evals/publish_langfuse.py
```

The PowerShell runner looks for `pass-cli` on `PATH`, then at `C:\Users\Miles\AppData\Local\Programs\ProtonPass\pass-cli.exe`. The wrappers run the child with the repository virtualenv interpreter, so `python -m app` uses `.venv` even when `python` on `PATH` is a different install.

Bash or Make:

```bash
./scripts/with-secrets.sh python -m app
make run-secrets
make prompt-sync-secrets
make langfuse-setup-secrets
make eval-publish-secrets
```

If `.env.pass` is absent, the wrappers run the command unchanged. Existing `.env` workflows keep working.

If `pass-cli` is missing or not logged in, the wrapper prints an actionable message and exits.

## What this does not do

- It does not move current Langfuse or model keys out of `.env`.
- It does not commit secret values. `.env.pass.example` holds comments and the reference syntax only.
- CI does not need Proton Pass. Tests mock the loader and do not call a real `pass-cli`.
