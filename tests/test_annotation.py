from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.annotation import (
    export_annotation_agreement,
    list_sample_trace_ids,
    maybe_write_human_ratings,
    sample_traces_to_queue,
)
from app.langfuse_setup import (
    HUMAN_NOTE_QUALITY,
    WEEKLY_QUEUE_NAME,
    ensure_queue,
    ensure_score_configs,
)
from app.settings import Settings


class _FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "error",
                request=httpx.Request("GET", "http://langfuse.test"),
                response=httpx.Response(self.status_code),
            )

    def json(self) -> Any:
        return self._payload


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="local",
        llm_provider="offline",
        langfuse_public_key="pk-lf-test",
        langfuse_secret_key="sk-lf-test",
        langfuse_base_url="http://langfuse.test",
    )


def test_ensure_score_configs_creates_human_boolean_and_categorical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[dict[str, Any]] = []

    def fake_get(settings: Settings, path: str) -> _FakeResponse:
        assert path == "/api/public/score-configs"
        return _FakeResponse({"data": []})

    def fake_post(settings: Settings, path: str, payload: dict[str, Any]) -> _FakeResponse:
        created.append(payload)
        return _FakeResponse({"id": f"id-{payload['name']}"})

    monkeypatch.setattr("app.langfuse_setup._get", fake_get)
    monkeypatch.setattr("app.langfuse_setup._post", fake_post)
    ids = ensure_score_configs(_settings())
    names = {item["name"]: item for item in created}
    assert names["human_decision_correct"]["dataType"] == "BOOLEAN"
    assert names["human_cost_code_correct"]["dataType"] == "BOOLEAN"
    assert names["human_review_note_quality"]["dataType"] == "CATEGORICAL"
    labels = [item["label"] for item in names["human_review_note_quality"]["categories"]]
    assert labels == ["good", "acceptable", "poor"]
    assert "human_decision_correct" in ids


def test_ensure_score_configs_is_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    posts = {"n": 0}

    def fake_get(settings: Settings, path: str) -> _FakeResponse:
        return _FakeResponse(
            {
                "data": [
                    {"name": "human_decision_correct", "id": "existing-decision"},
                    {"name": "human_cost_code_correct", "id": "existing-code"},
                    {"name": "human_review_note_quality", "id": "existing-note"},
                    {"name": "review-decision", "id": "rd"},
                    {"name": "rationale-quality", "id": "rq"},
                    {"name": "retrieval_top_score", "id": "rts"},
                    {"name": "retrieval_relevant", "id": "rr"},
                    {"name": "policy_checks_passed", "id": "pc"},
                    {"name": "model_confidence", "id": "mc"},
                    {"name": "decision", "id": "d"},
                    {"name": "approval_basis", "id": "ab"},
                    {"name": "gate_overall", "id": "go"},
                    {"name": "gate_cost-code-exact", "id": "gcc"},
                    {"name": "gate_decision-exact", "id": "gde"},
                    {"name": "gate_retrieval-exact", "id": "gre"},
                    {"name": "gate_decision-hard", "id": "gdh"},
                    {"name": "samples_needed_cost_code_exact", "id": "sn-cce"},
                    {"name": "samples_needed_decision_exact", "id": "sn-de"},
                    {"name": "samples_needed_retrieval_exact", "id": "sn-re"},
                ]
            }
        )

    def fake_post(settings: Settings, path: str, payload: dict[str, Any]) -> _FakeResponse:
        posts["n"] += 1
        return _FakeResponse({"id": "new"})

    monkeypatch.setattr("app.langfuse_setup._get", fake_get)
    monkeypatch.setattr("app.langfuse_setup._post", fake_post)
    ids = ensure_score_configs(_settings())
    assert posts["n"] == 0
    assert ids["human_decision_correct"] == "existing-decision"


def test_ensure_weekly_queue_reuses_existing(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(settings: Settings, path: str) -> _FakeResponse:
        return _FakeResponse({"data": [{"name": WEEKLY_QUEUE_NAME, "id": "queue-weekly"}]})

    def fake_post(settings: Settings, path: str, payload: dict[str, Any]) -> _FakeResponse:
        raise AssertionError("should not create an existing queue")

    monkeypatch.setattr("app.langfuse_setup._get", fake_get)
    monkeypatch.setattr("app.langfuse_setup._post", fake_post)
    queue_id = ensure_queue(
        _settings(),
        ["a", "b", "c"],
        name=WEEKLY_QUEUE_NAME,
        description="weekly",
    )
    assert queue_id == "queue-weekly"


def test_list_sample_uses_observations_v2_not_traces(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_get_query(settings: Settings, path: str, params: dict[str, Any]) -> _FakeResponse:
        seen.append(path)
        assert path == "/api/public/v2/observations"
        assert params["isRootObservation"] == "true"
        assert params["name"] == "invoice.process"
        assert params["level"] == "WARNING"
        return _FakeResponse(
            {
                "data": [
                    {"traceId": "t1", "level": "WARNING"},
                    {"traceId": "t1", "level": "WARNING"},
                    {"traceId": "t2", "level": "WARNING"},
                ],
                "meta": {},
            }
        )

    monkeypatch.setattr("app.annotation._get_query", fake_get_query)
    ids = list_sample_trace_ids(_settings(), limit=10, sample_filter="warning")
    assert ids == ["t1", "t2"]
    assert seen == ["/api/public/v2/observations"]


def test_sample_skips_traces_already_in_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    posted: list[str] = []

    monkeypatch.setattr(
        "app.annotation.ensure_score_configs",
        lambda settings: {
            "human_decision_correct": "1",
            "human_cost_code_correct": "2",
            "human_review_note_quality": "3",
        },
    )
    monkeypatch.setattr(
        "app.annotation.ensure_queue",
        lambda *args, **kwargs: "queue-weekly",
    )
    monkeypatch.setattr(
        "app.annotation.existing_queue_object_ids",
        lambda settings, queue_id: {"t1"},
    )
    monkeypatch.setattr(
        "app.annotation.list_sample_trace_ids",
        lambda settings, limit, sample_filter: ["t1", "t2"],
    )

    def fake_post(settings: Settings, path: str, payload: dict[str, Any]) -> _FakeResponse:
        posted.append(str(payload["objectId"]))
        return _FakeResponse({"id": "item"})

    monkeypatch.setattr("app.annotation._post", fake_post)
    result = sample_traces_to_queue(_settings(), limit=2, sample_filter="recent")
    assert posted == ["t2"]
    assert result["added"] == ["t2"]
    assert result["skipped_already_queued"] == ["t1"]


def test_export_reports_null_agreement_when_no_annotations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.annotation._paginate_scores", lambda settings, names: [])
    report = export_annotation_agreement(_settings())
    assert report["n_annotated_traces"] == 0
    assert report["agreement"] is None
    assert report["annotations"] == []
    assert "not reported" in report["note"]


def test_export_agreement_uses_measured_human_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.annotation._paginate_scores",
        lambda settings, names: [
            {
                "name": HUMAN_NOTE_QUALITY,
                "value": "good",
                "subject": {"kind": "trace", "id": "trace-a"},
            },
            {
                "name": HUMAN_NOTE_QUALITY,
                "value": "poor",
                "subject": {"kind": "trace", "id": "trace-b"},
            },
        ],
    )
    monkeypatch.setattr(
        "app.annotation._generation_rationale",
        lambda settings, trace_id: (
            "OFFLINE DETERMINISTIC MODEL: ok" if trace_id == "trace-a" else ""
        ),
    )
    report = export_annotation_agreement(_settings())
    assert report["n_note_quality_labels"] == 2
    assert report["human_note_scores"] == {"trace-a": 1.0, "trace-b": 0.0}
    assert report["judge_scores"]["trace-a"] == 1.0
    assert report["judge_scores"]["trace-b"] == 0.0
    assert report["agreement"] == 1.0


def test_write_human_ratings_refuses_empty_export(tmp_path: object) -> None:
    from pathlib import Path

    path = Path(str(tmp_path)) / "human_ratings.json"
    with pytest.raises(SystemExit, match="no human note-quality"):
        maybe_write_human_ratings({"annotations": []}, path)
    assert not path.exists()
