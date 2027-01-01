from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

import pytest

from app.invoice.models import Invoice
from app.invoice.pipeline import process_invoice, process_invoice_payload
from app.settings import Settings
from app.tracing.client import ObservationHandle, TraceContext, Tracer


class _RecordingInner:
    def __init__(self, name: str, trace_id: str) -> None:
        self.name = name
        self.trace_id = trace_id
        self.id = name
        self.updates: list[dict[str, Any]] = []

    def update(self, **kwargs: Any) -> None:
        self.updates.append(kwargs)


class RecordingTracer(Tracer):
    """Offline stand-in that records observation updates and scores."""

    enabled = True

    def __init__(self) -> None:
        self.observations: dict[str, _RecordingInner] = {}
        self.scores: list[dict[str, Any]] = []
        self.prompt_tags: list[str] = []
        self._trace_id = "trace-test"

    @contextmanager
    def start_trace(
        self, name: str, context: TraceContext, **input_data: Any
    ) -> Iterator[ObservationHandle]:
        inner = _RecordingInner(name, self._trace_id)
        self.observations[name] = inner
        handle = ObservationHandle(inner)
        try:
            yield handle
        except Exception as exc:
            handle.record_error(exc)
            raise

    @contextmanager
    def observation(
        self,
        name: str,
        *,
        as_type: str = "span",
        **kwargs: Any,
    ) -> Iterator[ObservationHandle]:
        inner = _RecordingInner(name, self._trace_id)
        self.observations[name] = inner
        handle = ObservationHandle(inner)
        try:
            yield handle
        except Exception as exc:
            handle.record_error(exc)
            raise

    def score(self, **kwargs: Any) -> None:
        self.scores.append(kwargs)

    @contextmanager
    def prompt_attributes(self, *, tags: list[str]) -> Iterator[None]:
        self.prompt_tags = list(tags)
        yield

    def levels(self, name: str) -> list[str]:
        return [
            str(update["level"]) for update in self.observations[name].updates if "level" in update
        ]

    def status_messages(self, name: str) -> list[str]:
        return [
            str(update["status_message"])
            for update in self.observations[name].updates
            if "status_message" in update
        ]

    def score_map(self) -> dict[str, dict[str, Any]]:
        return {str(item["name"]): item for item in self.scores}


def _settings(
    *,
    retrieval_mode: Literal["normal", "wrong_policy"] = "normal",
    retrieval_min_score: float = 0.1,
) -> Settings:
    return Settings(
        _env_file=None,
        app_env="local",
        llm_provider="offline",
        retrieval_mode=retrieval_mode,
        retrieval_min_score=retrieval_min_score,
    )


def _invoice(**kwargs: object) -> Invoice:
    payload = {
        "invoice_id": "INV-T1",
        "supplier_name": "Sample Soft Ltd",
        "invoice_date": "2026-06-01",
        "currency": "GBP",
        "net_amount": 50.0,
        "vat_amount": 10.0,
        "gross_amount": 60.0,
        "description": "Cloud software subscription",
        "document_type": "invoice",
    }
    payload.update(kwargs)
    return Invoice.model_validate(payload)


def test_approve_run_writes_scores_without_warning() -> None:
    tracer = RecordingTracer()
    result = process_invoice(_invoice(), settings=_settings(), tracer=tracer)
    assert result.decision == "approve"
    assert "WARNING" not in tracer.levels("policy.retrieve")
    assert "WARNING" not in tracer.levels("policy.checks")
    assert "WARNING" not in tracer.levels("invoice.process")
    scores = tracer.score_map()
    assert scores["retrieval_top_score"]["data_type"] == "NUMERIC"
    assert scores["retrieval_top_score"]["value"] >= 0.1
    assert scores["retrieval_relevant"]["value"] == 1.0
    assert scores["policy_checks_passed"]["value"] == 1.0
    assert scores["model_confidence"]["value"] == result.suggestion.confidence
    assert scores["decision"]["value"] == "approve"
    assert scores["decision"]["data_type"] == "CATEGORICAL"
    assert scores["approval_basis"]["value"] == "deterministic"
    assert scores["approval_basis"]["data_type"] == "CATEGORICAL"


def test_wrong_policy_sets_warning_and_failed_scores() -> None:
    tracer = RecordingTracer()
    result = process_invoice(
        _invoice(),
        settings=_settings(retrieval_mode="wrong_policy"),
        tracer=tracer,
    )
    assert result.decision == "review"
    assert "WARNING" in tracer.levels("policy.retrieve")
    assert "0.01" in " ".join(tracer.status_messages("policy.retrieve"))
    assert "POL-CATERING" in " ".join(tracer.status_messages("policy.retrieve"))
    assert "WARNING" in tracer.levels("policy.checks")
    assert "retrieval_relevant" in " ".join(tracer.status_messages("policy.checks"))
    assert "WARNING" in tracer.levels("invoice.process")
    scores = tracer.score_map()
    assert scores["retrieval_top_score"]["value"] == 0.01
    assert scores["retrieval_relevant"]["value"] == 0.0
    assert scores["policy_checks_passed"]["value"] == 0.0
    assert scores["decision"]["value"] == "review"
    assert scores["approval_basis"]["value"] == "blocked_score"


def test_failed_amount_check_marks_root_warning() -> None:
    tracer = RecordingTracer()
    result = process_invoice(
        _invoice(
            net_amount=400.0,
            vat_amount=80.0,
            gross_amount=480.0,
            description="Staff rail travel",
        ),
        settings=_settings(),
        tracer=tracer,
    )
    assert result.decision == "review"
    assert "WARNING" not in tracer.levels("policy.retrieve")
    assert "WARNING" in tracer.levels("policy.checks")
    assert "amount_limit" in " ".join(tracer.status_messages("policy.checks"))
    assert "WARNING" in tracer.levels("invoice.process")


def test_schema_failure_sets_error_and_scores() -> None:
    tracer = RecordingTracer()
    result = process_invoice_payload(
        {
            "invoice_id": "INV-BAD",
            "supplier_name": "Sample Soft Ltd",
            "invoice_date": "2026-06-01",
            "currency": "GBP",
            "net_amount": 50.0,
            "vat_amount": 10.0,
            "description": "Cloud software subscription",
        },
        settings=_settings(),
        tracer=tracer,
    )
    assert result.decision == "review"
    assert "ERROR" in tracer.levels("invoice.process")
    scores = tracer.score_map()
    assert scores["retrieval_top_score"]["value"] == 0.0
    assert scores["retrieval_relevant"]["value"] == 0.0
    assert scores["policy_checks_passed"]["value"] == 0.0
    assert scores["decision"]["value"] == "review"
    assert scores["approval_basis"]["value"] == "blocked_schema"


def test_raising_retrieve_sets_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object, **_kwargs: object) -> list[object]:
        raise RuntimeError("retriever unavailable")

    monkeypatch.setattr("app.invoice.pipeline.retrieve_policies", boom)
    tracer = RecordingTracer()
    with pytest.raises(RuntimeError, match="retriever unavailable"):
        process_invoice(_invoice(), settings=_settings(), tracer=tracer)
    assert "ERROR" in tracer.levels("policy.retrieve")
    assert "ERROR" in tracer.levels("invoice.process")


def test_retrieval_min_score_default_is_documented() -> None:
    settings = _settings()
    assert settings.retrieval_min_score == 0.1
