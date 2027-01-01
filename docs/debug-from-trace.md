# Debug a failed run from its trace

A failed or routed invoice should be diagnosable from one Langfuse trace.

## Worked failure: wrong policy retrieved

The sample can be forced to retrieve the catering policy for a software invoice:

```bash
export APP_ENV=local
export RETRIEVAL_MODE=wrong_policy
python -m app --invoice data/invoices/inv-1001-software.json
```

Expected result: `decision` is `review`. The model is not allowed to approve.

Open the trace named `invoice.process` and read the nested observations in order:

1. `policy.retrieve` (`retriever`). The output lists `POL-CATERING` and cost code `6500`. The software invoice description talks about a licence, so this retrieval is wrong. The observation is `WARNING` because the top score `0.01` is below `RETRIEVAL_MIN_SCORE` (default `0.1`).
2. `cost_code.suggest` (`generation`). The model, or the labelled offline stand-in, still runs. It suggests `6500` because that is the only retrieved policy. A low retrieval score does not skip the model call, so the generation remains on the trace for diagnosis.
3. `policy.checks` (`guardrail`). `retrieval_relevant` fails because the catering hit score is below `RETRIEVAL_MIN_SCORE`. The observation is `WARNING` and the status message lists the failed rules.
4. The root observation `invoice.process` is `WARNING` when the decision is `review` because a check failed. Its output shows `decision: review` and the failed rule ids.

The cause is the retrieval step, not the approval rule. Restore `RETRIEVAL_MODE=normal` after the demo.

## Find bad traces fast

On Langfuse 4 in `events_only` mode, open the trace list and:

1. Filter by observation **level** `WARNING`. Broken retrieval, failed checks, and review-routed roots appear without opening each trace.
2. Filter by score `retrieval_relevant` equal to `false`. That isolates runs whose top retrieval score was below `RETRIEVAL_MIN_SCORE`.
3. Open a flagged trace. `policy.retrieve` and `policy.checks` carry the status message. Scores on the trace are `retrieval_top_score`, `retrieval_relevant`, `policy_checks_passed`, `model_confidence`, `decision` and `approval_basis`.

To watch retrieval quality over time, add a dashboard widget:

1. Open **Dashboards** and the invoice dashboard, or create one.
2. Add a widget on the **Scores** view.
3. Choose score name `retrieval_top_score` and aggregation average.
4. Save. `make dashboards` creates this widget on `Invoice quality cost speed errors` and `POC - Engineering`.

`RETRIEVAL_MIN_SCORE` defaults to `0.1`. Raise it to flag weaker matches. The same threshold drives the `retrieval_relevant` check.

## Silent failure: confident but wrong

A model can return a plausible cost code, a high self-reported confidence, and a fluent rationale, while the invoice is still too weak to approve. That failure is silent if every observation stays `DEFAULT` and the pipeline treats confidence as permission to approve.

Worked case: synthetic invoice `INV-2012`, description `Software subscription for various maybe items`, £24. A real `qwen2.5-0.5b-instruct` run can suggest cost code `7200` with confidence `0.95`. The expected decision is `review`.

How to see it after this change:

1. Filter the trace list by observation level `WARNING`.
2. Open `invoice.process`. The decision is `review`. The status message lists the failed checks and the approval basis.
3. Open `policy.checks`. `description_specific` fails because the description uses hedging terms such as `various` and `maybe`. Other auto-approve checks may also fail: `retrieval_auto_approve_score`, `retrieval_margin`, `code_matches_top_policy`, `rationale_consistent`, or `self_consistency`.
4. Read score `approval_basis`. For this invoice it is `blocked_vague`. Score `model_confidence` still records the model's own number, so a high confidence next to a blocked basis is visible.
5. Score `policy_checks_passed` is `false`.

Self-reported confidence may only lower trust. A value below `CONFIDENCE_THRESHOLD` (default `0.7`) routes to review. A value at or above that threshold is not sufficient to approve. Auto-approval needs deterministic evidence computed in code:

- top retrieval score at least `RETRIEVAL_AUTO_APPROVE_MIN_SCORE` (default `0.3`, higher than `RETRIEVAL_MIN_SCORE`)
- margin over the second hit at least `RETRIEVAL_AUTO_APPROVE_MARGIN` (default `0.15`)
- a specific description: no hedging terms, and at least `MIN_DESCRIPTION_CONTENT_WORDS` content words (default `2`)
- suggested cost code equal to the top retrieved policy's cost code
- a rationale that does not name invoice fields absent from the input, and does not argue for review
- optional second sample agreement when `SELF_CONSISTENCY_ENABLED=true` (default `false`)

`RETRIEVAL_MIN_SCORE` still marks weak retrieval as `WARNING`. It is a lower floor than the auto-approve score.

## Other common causes

| Trace signal | Likely cause |
|---|---|
| `policy.retrieve` is `WARNING` or returns no hits | The invoice text matches no policy keyword, or the top score is below `RETRIEVAL_MIN_SCORE` |
| `policy.checks` or `invoice.process` is `WARNING` | A deterministic check failed and the invoice was routed to review |
| A hit is marked stale | The policy `effective_to` date is before the invoice date |
| Two live cost codes in retrieval | Conflicting policies |
| Generation `level=ERROR` | Model or provider failure |
| `confidence` failed | Self-reported score below `CONFIDENCE_THRESHOLD`. A high score does not approve on its own |
| `description_specific` failed | Hedging terms such as `various` or `maybe`, or too few content words |
| `retrieval_auto_approve_score` or `retrieval_margin` failed | Top score or lead over the second hit is too weak to auto-approve |
| `code_matches_top_policy` failed | Suggested cost code is not the top retrieved policy's code |
| `rationale_consistent` failed | Rationale names an absent invoice field, or argues for review |
| `approval_basis` is `blocked_vague` or another `blocked_*` value | Auto-approval was refused; read the failed checks on `policy.checks` |
| `prompt_injection` failed | Instruction-like text in the invoice |
