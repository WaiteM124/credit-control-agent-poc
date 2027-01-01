# Annotate, annotation queues, and comments

Use these three Langfuse tools for different jobs on a proof of concept. They are not interchangeable.

| Tool | Use it when | Do not use it for |
|---|---|---|
| **Annotate** on a single trace | A developer or reviewer needs to score one run while debugging | A weekly batch, or a discussion that is not a score |
| **Annotation queue** | A client SME reviews a sample of 30-50 invoices on a cadence | One-off debugging, or a handover note that is not a label |
| **Comments** | A decision, disagreement, or handover needs a written record on the trace | Replacing a structured score that later evals must read |

## Score configs for human review

`make langfuse-setup` creates these configs if they are missing:

| Name | Type | Meaning |
|---|---|---|
| `human_decision_correct` | boolean | True when the automated approve or review decision matches the reviewer |
| `human_cost_code_correct` | boolean | True when the suggested cost code is the code the reviewer would assign |
| `human_review_note_quality` | categorical: `good`, `acceptable`, `poor` | Quality of the model rationale or review note |

The same command still creates the operational scores (`decision`, `model_confidence`, `approval_basis`, and the retrieval scores) and the existing `invoice-human-review` queue used when a run is routed to a person.

## Weekly SME sample

1. Run `make langfuse-setup`.
2. Process invoices so traces exist.
3. Add a sample to the weekly queue:

```bash
make annotation-sample
# or, WARNING roots only:
python -m app.annotation sample --limit 40 --filter warning
```

`--limit` defaults to 40, inside the 30-50 range that is large enough for a weekly client SME pass and small enough to finish. `--filter recent` takes the most recent `invoice.process` roots. `--filter warning` takes roots whose observation level is `WARNING`.

The sampler skips traces already on the queue.

Langfuse 4.107 in `events_only` mode does **not** serve `GET /api/public/traces`. That call returns HTTP 404 with a message that the endpoint is unavailable in events_only mode. Sampling therefore lists `GET /api/public/v2/observations` with `isRootObservation=true` and `name=invoice.process`. If that observations call fails on another deployment, add traces in the UI: open Tracing, select the rows, choose **Add to queue**, and pick `Invoice review - weekly sample`.

The public API on 4.107 can create and list annotation queues and add items. It has no PATCH to change an existing queue's score configs. If a queue was created with the wrong configs, create a new queue in the UI under **Human Annotation** or delete the old queue in the UI and run `make langfuse-setup` again.

Process the queue in the UI: **Human Annotation**, open `Invoice review - weekly sample`, then **Process queue**. Score the three human configs and mark the item complete.

## Judge calibration

After the SME sample is scored, export the annotations and compare `human_review_note_quality` with the AI judge:

```bash
make annotation-export
```

The command writes `var/annotation_agreement.json`. Agreement treats `good` and `acceptable` as a pass and `poor` as a fail, then compares that with the judge score threshold `0.5`. If Langfuse returns no note-quality annotations, `agreement` is `null` and the report says so. The export does not invent labels.

`evals/human_ratings.json` stays the synthetic calibration file used by `make eval-judge`. To write a measured ratings file from live annotations:

```bash
python -m app.annotation export --human-ratings-out var/human_ratings_from_langfuse.json
```

That path refuses to write when there are no note-quality annotations.

Use disagreements to decide whether the judge prompt, the score rubric, or the invoice checks need work. Do not treat one weekly sample as a production quality claim.

## Comments

Add a comment on the trace when the record is a decision or a handover, not a score:

- why a WARNING run was accepted or sent back
- a client SME question that the next reviewer must see
- a prompt or policy change agreed after looking at the trace

Comments are available in the UI and through `GET`/`POST /api/public/comments`. Langfuse documents that comments are not included in exports. If a note must travel with a score export, put it on the score comment as well.

## Single-trace annotate

Open the trace, click **Annotate**, and add the human score configs. Use this for a debug session. Move to the weekly queue when the work is a sample, not a one-off.
