# Five-minute demo

Use the labelled offline model unless a real provider is configured. Say that clearly.

1. Start Langfuse: `make langfuse-up`.
2. Load throwaway keys from `deploy/langfuse/.env` into the shell. Do not print them:
   ```bash
   set -a
   source deploy/langfuse/.env
   set +a
   export LANGFUSE_PUBLIC_KEY="$LANGFUSE_INIT_PROJECT_PUBLIC_KEY"
   export LANGFUSE_SECRET_KEY="$LANGFUSE_INIT_PROJECT_SECRET_KEY"
   export LANGFUSE_BASE_URL=http://localhost:3000
   ```
3. Sync prompts: `make prompt-sync`.
4. Create the review queue and dashboards: `make langfuse-setup`, then `make dashboards` if you want to re-run dashboard provisioning on its own.
5. Process a clean software invoice: `python -m app --invoice data/invoices/inv-1001-software.json`. The result JSON is on stdout. Show `approve` only if every deterministic check passed. The same CLI dispatches through the active domain adapter; this demo uses the invoice example.
6. Process the high-value travel invoice: `python -m app --invoice data/invoices/inv-1002-travel-high.json`. Show `review`.
7. Break retrieval on purpose: `RETRIEVAL_MODE=wrong_policy python -m app --invoice data/invoices/inv-1001-software.json`. Filter the trace list by level `WARNING` or by score `retrieval_relevant` = false. Open the trace and show that `policy.retrieve` returned `POL-CATERING` with a WARNING.
8. Run `make eval` and say the scores come from `offline-deterministic-credit-control-agent`, not from a real model.
9. Open Langfuse and show traces, nested observations, masked bank details, prompt links, the dataset and the review queue.
