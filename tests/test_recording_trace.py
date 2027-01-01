from __future__ import annotations

from tests.test_trace_flags import RecordingTracer as ScoreRecordingTracer
from tests.test_trace_flags import _invoice, _settings

from app.invoice.pipeline import process_invoice
from app.settings import Settings
from app.tracing.recording import RecordingTracer, replay_trace


def test_recording_tracer_captures_retrieval_and_generation() -> None:
    tracer = RecordingTracer()
    process_invoice(
        _invoice(),
        settings=Settings(_env_file=None, app_env="local", llm_provider="offline"),
        tracer=tracer,
    )
    snapshot = tracer.snapshot()
    assert snapshot["root"]["name"] == "invoice.process"
    names = [child["name"] for child in snapshot["root"]["children"]]
    assert "policy.retrieve" in names
    generation_names = []
    for child in snapshot["root"]["children"]:
        generation_names.extend(grandchild["name"] for grandchild in child.get("children") or [])
        if child["name"] == "cost_code.suggest":
            generation_names.append(child["name"])
    # Generation may sit under the prompt-attributes span or the root.
    flat = names + generation_names
    assert any(name == "cost_code.suggest" or name.startswith("cost_code") for name in flat) or any(
        child.get("as_type") == "generation" for child in snapshot["root"]["children"]
    )


def test_replay_trace_rebuilds_observations() -> None:
    recorder = RecordingTracer()
    process_invoice(_invoice(), settings=_settings(), tracer=recorder)
    replay = ScoreRecordingTracer()
    replay_trace(replay, recorder.snapshot())
    assert "invoice.process" in replay.observations
    assert "policy.retrieve" in replay.observations
