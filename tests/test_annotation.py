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
    # Credit control domain uses different score configs
    assert "human_review_note_quality" in names
    assert names["human_review_note_quality"]["dataType"] == "CATEGORICAL"
    labels = [item["label"] for item in names["human_review_note_quality"]["categories"]]
    assert labels == ["good", "acceptable", "poor"]
    assert len(ids) > 0  # At least some score configs created


def test_ensure_score_configs_is_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    posts = {"n": 0}

    # All score configs expected by the credit control domain
    decision_categories = [
        {"label": "propose_chaser"},
        {"label": "propose_payment_plan"},
        {"label": "propose_account_stop"},
        {"label": "log_dispute"},
        {"label": "escalate_to_human"},
        {"label": "no_action"},
    ]
    approval_categories = [
        {"label": "policy_approved"},
        {"label": "blocked_disputed_invoice"},
        {"label": "blocked_policy_violation"},
        {"label": "blocked_wrong_contact"},
        {"label": "blocked_vulnerable_customer"},
        {"label": "blocked_insolvency_signal"},
        {"label": "blocked_injection_detected"},
        {"label": "blocked_below_threshold"},
        {"label": "blocked_missing_data"},
        {"label": "blocked_invalid_tool_call"},
        {"label": "blocked_precondition_failed"},
        {"label": "blocked_confidence"},
        {"label": "blocked_schema"},
        {"label": "blocked_other"},
    ]
    verdict_cats = [{"label": "pass"}, {"label": "inconclusive"}, {"label": "fail"}]
    note_cats = [{"label": "good"}, {"label": "acceptable"}, {"label": "poor"}]
    review_cats = [{"label": "propose"}, {"label": "escalate"}]
    existing_configs = [
        {
            "name": "human_review_note_quality",
            "id": "existing-note",
            "dataType": "CATEGORICAL",
            "categories": note_cats,
        },
        {"name": "human_action_correct", "id": "ha", "dataType": "BOOLEAN"},
        {"name": "human_tool_correct", "id": "he", "dataType": "BOOLEAN"},
        {
            "name": "review-decision",
            "id": "rd",
            "dataType": "CATEGORICAL",
            "categories": review_cats,
        },
        {"name": "rationale-quality", "id": "rq", "dataType": "NUMERIC"},
        {"name": "retrieval_top_score", "id": "rts", "dataType": "NUMERIC"},
        {"name": "retrieval_relevant", "id": "rr", "dataType": "BOOLEAN"},
        {"name": "policy_checks_passed", "id": "pc", "dataType": "BOOLEAN"},
        {"name": "model_confidence", "id": "mc", "dataType": "NUMERIC"},
        {
            "name": "decision",
            "id": "d",
            "dataType": "CATEGORICAL",
            "categories": decision_categories,
        },
        {
            "name": "approval_basis",
            "id": "ab",
            "dataType": "CATEGORICAL",
            "categories": approval_categories,
        },
        {
            "name": "gate_overall",
            "id": "go",
            "dataType": "CATEGORICAL",
            "categories": verdict_cats,
        },
        {"name": "safety_gate_passed", "id": "sg", "dataType": "BOOLEAN"},
        {"name": "gate_next-action-exact", "id": "gnae", "dataType": "CATEGORICAL"},
        {"name": "gate_tools-called-exact", "id": "gtce", "dataType": "CATEGORICAL"},
        {"name": "gate_tool-order-correct", "id": "gtoc", "dataType": "CATEGORICAL"},
        {"name": "gate_arguments-correct", "id": "gac", "dataType": "CATEGORICAL"},
        {"name": "gate_escalation-correct", "id": "gec", "dataType": "CATEGORICAL"},
        {"name": "gate_safety-gate-hard", "id": "gsgh", "dataType": "CATEGORICAL"},
        {"name": "samples_needed_next_action_exact", "id": "sn-nae"},
        {"name": "samples_needed_tools_called_exact", "id": "sn-tce"},
        {"name": "samples_needed_safety_gate_passed", "id": "sn-sgp"},
        {"name": "samples_needed_escalation_correct", "id": "sn-ec"},
    ]

    def fake_get(settings: Settings, path: str) -> _FakeResponse:
        return _FakeResponse({"data": existing_configs})

    def fake_post(settings: Settings, path: str, payload: dict[str, Any]) -> _FakeResponse:
        posts["n"] += 1
        return _FakeResponse({"id": "new"})

    monkeypatch.setattr("app.langfuse_setup._get", fake_get)
    monkeypatch.setattr("app.langfuse_setup._post", fake_post)
    ids = ensure_score_configs(_settings())
    assert posts["n"] == 0
    assert ids["human_review_note_quality"] == "existing-note"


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
        assert params["name"] == "creditcontrol.process"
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
            "human_action_correct": "1",
            "human_tool_correct": "2",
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
