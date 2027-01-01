"""Local human-review queue, with optional Langfuse annotation-queue export."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.domain_config import load_domain
from app.invoice.models import Invoice, WorkflowResult
from app.paths import repo_root
from app.settings import Settings
from app.tracing.client import Tracer
from app.tracing.masking import mask_value


def queue_path(settings: Settings) -> Path:
    path = Path(settings.review_queue_path)
    if not path.is_absolute():
        path = repo_root() / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def enqueue_review(
    result: WorkflowResult,
    invoice: Invoice,
    *,
    settings: Settings,
    tracer: Tracer,
) -> None:
    record = {
        "queued_at": datetime.now(UTC).isoformat(),
        "invoice_id": invoice.invoice_id,
        "trace_id": result.trace_id,
        "decision": result.decision,
        "reasons": result.reasons,
        "cost_code": result.cost_code,
        "retrieved_policy_ids": result.retrieved_policy_ids,
        "invoice": invoice.model_dump(mode="json"),
        "invoice_masked": mask_value(invoice.model_dump(mode="json")),
        "status": "pending",
    }
    path = queue_path(settings)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str) + "\n")
    _enqueue_langfuse(result, tracer=tracer)


def _enqueue_langfuse(result: WorkflowResult, *, tracer: Tracer) -> None:
    client = tracer.client
    if client is None or not result.trace_id:
        return
    try:
        queues = client.api.annotation_queues.list_queues()
        queue_id = None
        for item in getattr(queues, "data", []) or []:
            if getattr(item, "name", None) == load_domain().review_queue:
                queue_id = item.id
                break
        if queue_id is None:
            return
        client.api.annotation_queues.create_queue_item(
            queue_id,
            object_id=result.trace_id,
            object_type="TRACE",
        )
    except Exception:
        return


def read_queue(settings: Settings) -> list[dict[str, Any]]:
    path = queue_path(settings)
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def write_queue(settings: Settings, rows: list[dict[str, Any]]) -> None:
    path = queue_path(settings)
    path.write_text(
        "".join(json.dumps(row, default=str) + "\n" for row in rows),
        encoding="utf-8",
    )
