from __future__ import annotations

from tests.test_trace_flags import RecordingTracer, _invoice, _settings

from app.invoice.pipeline import process_invoice


def test_generation_records_resolved_model_id_and_version() -> None:
    tracer = RecordingTracer()
    process_invoice(_invoice(), settings=_settings(), tracer=tracer)
    generation = tracer.observations["cost_code.suggest"]
    merged: dict[str, object] = {}
    for update in generation.updates:
        merged.update(update)
    metadata = merged.get("metadata")
    assert isinstance(metadata, dict)
    assert metadata["model_id"] == "offline-deterministic-invoice-coder"
    assert metadata["model_version"] == "offline-deterministic-invoice-coder"
    assert merged.get("model") == "offline-deterministic-invoice-coder"
