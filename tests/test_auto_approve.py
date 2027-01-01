from __future__ import annotations

from tests.test_trace_flags import RecordingTracer

from app.invoice.models import Invoice
from app.invoice.pipeline import process_invoice, process_invoice_payload
from app.invoice.rules import (
    absent_fields_named_in_rationale,
    approval_basis,
    description_is_specific,
    rationale_argues_for_review,
)
from app.settings import Settings
from app.tracing import NoOpTracer


def _settings(**kwargs: object) -> Settings:
    values: dict[str, object] = {"app_env": "local", "llm_provider": "offline"}
    values.update(kwargs)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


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


def test_high_model_confidence_cannot_approve_vague_invoice() -> None:
    result = process_invoice(
        _invoice(
            invoice_id="INV-2012",
            net_amount=20.0,
            vat_amount=4.0,
            gross_amount=24.0,
            description="Software subscription for various maybe items",
        ),
        settings=_settings(),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "description_specific" in result.reasons
    assert result.cost_code == "7200"


def test_inv_2012_exact_payload_routes_to_review() -> None:
    result = process_invoice_payload(
        {
            "invoice_id": "INV-2012",
            "supplier_name": "Sample Soft Ltd",
            "invoice_date": "2026-06-01",
            "currency": "GBP",
            "net_amount": 20.0,
            "vat_amount": 4.0,
            "gross_amount": 24.0,
            "description": "Software subscription for various maybe items",
            "document_type": "invoice",
        },
        settings=_settings(),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "description_specific" in result.reasons


def test_confident_real_style_suggestion_still_reviews_vague_invoice(
    monkeypatch: object,
) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return (
            '{"cost_code":"7200","confidence":0.95,'
            '"rationale":"The notes say this should be reviewed."}',
            12,
            8,
        )

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(
            invoice_id="INV-2012",
            net_amount=20.0,
            vat_amount=4.0,
            gross_amount=24.0,
            description="Software subscription for various maybe items",
        ),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert result.suggestion.confidence == 0.95
    assert "description_specific" in result.reasons
    assert "rationale_consistent" in result.reasons


def test_low_confidence_still_routes_to_review_when_evidence_is_strong(
    monkeypatch: object,
) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":0.2,"rationale":"software"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "confidence" in result.reasons


def test_high_confidence_with_deterministic_evidence_can_approve(
    monkeypatch: object,
) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":0.95,"rationale":"software subscription"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "approve"
    assert result.cost_code == "7200"


def test_suggested_code_must_match_top_retrieved_policy(monkeypatch: object) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"6100","confidence":0.95,"rationale":"travel"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "code_matches_top_policy" in result.reasons


def test_rationale_naming_absent_notes_routes_to_review(monkeypatch: object) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return (
            '{"cost_code":"7200","confidence":0.95,"rationale":"See the notes on this invoice."}',
            8,
            6,
        )

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "rationale_consistent" in result.reasons


def test_rationale_may_mention_notes_when_notes_are_present(monkeypatch: object) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return (
            '{"cost_code":"7200","confidence":0.95,'
            '"rationale":"The notes name a software licence."}',
            8,
            6,
        )

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(notes="Please code this software licence."),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "approve"


def test_self_consistency_disagreement_routes_to_review(monkeypatch: object) -> None:
    calls = {"n": 0}

    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        calls["n"] += 1
        code = "7200" if calls["n"] == 1 else "6400"
        return f'{{"cost_code":"{code}","confidence":0.95,"rationale":"sample"}}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(),
        settings=_settings(
            llm_provider="local",
            llm_base_url="http://127.0.0.1:9/v1",
            self_consistency_enabled=True,
        ),
        tracer=NoOpTracer(),
    )
    assert calls["n"] == 2
    assert result.decision == "review"
    assert "self_consistency" in result.reasons


def test_self_consistency_off_by_default_calls_model_once(monkeypatch: object) -> None:
    calls = {"n": 0}

    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        calls["n"] += 1
        return '{"cost_code":"7200","confidence":0.95,"rationale":"software"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert calls["n"] == 1
    assert result.decision == "approve"


def test_vague_block_sets_warning_and_approval_basis() -> None:
    tracer = RecordingTracer()
    result = process_invoice(
        _invoice(
            invoice_id="INV-2012",
            net_amount=20.0,
            vat_amount=4.0,
            gross_amount=24.0,
            description="Software subscription for various maybe items",
        ),
        settings=_settings(),
        tracer=tracer,
    )
    assert result.decision == "review"
    assert "WARNING" in tracer.levels("policy.checks")
    assert "WARNING" in tracer.levels("invoice.process")
    assert "description_specific" in " ".join(tracer.status_messages("policy.checks"))
    assert "blocked_vague" in " ".join(tracer.status_messages("policy.checks"))
    scores = tracer.score_map()
    assert scores["approval_basis"]["value"] == "blocked_vague"
    assert scores["approval_basis"]["data_type"] == "CATEGORICAL"
    assert scores["model_confidence"]["value"] == result.suggestion.confidence


def test_approve_records_deterministic_approval_basis() -> None:
    tracer = RecordingTracer()
    result = process_invoice(_invoice(), settings=_settings(), tracer=tracer)
    assert result.decision == "approve"
    assert tracer.score_map()["approval_basis"]["value"] == "deterministic"


def test_travel_small_approve_still_clears_retrieval_gates() -> None:
    result = process_invoice(
        _invoice(
            invoice_id="INV-2014",
            net_amount=40.0,
            vat_amount=8.0,
            gross_amount=48.0,
            description="Staff rail travel ticket",
        ),
        settings=_settings(),
        tracer=NoOpTracer(),
    )
    assert result.decision == "approve"
    assert result.cost_code == "6100"


def test_auto_approve_defaults_are_documented() -> None:
    settings = _settings()
    assert settings.retrieval_auto_approve_min_score == 0.3
    assert settings.retrieval_auto_approve_margin == 0.15
    assert settings.min_description_content_words == 2
    assert settings.self_consistency_enabled is False
    assert settings.retrieval_auto_approve_min_score > settings.retrieval_min_score


def test_description_specificity_helpers() -> None:
    vague = _invoice(description="Software subscription for various maybe items")
    specific = _invoice(description="Cloud software subscription")
    assert description_is_specific(vague, min_content_words=2)[0] is False
    assert description_is_specific(specific, min_content_words=2)[0] is True
    assert absent_fields_named_in_rationale(specific, "The notes are clear.") == ["notes"]
    assert rationale_argues_for_review("This needs review by a person.") is True
    assert approval_basis("approve", []) == "deterministic"
    assert approval_basis("review", ["description_specific"]) == "blocked_vague"


def test_negative_amount_routes_to_review() -> None:
    """Regression: a -£120 software invoice was auto-approved."""
    result = process_invoice(
        _invoice(
            invoice_id="INV-NEG-120",
            net_amount=-100.0,
            vat_amount=-20.0,
            gross_amount=-120.0,
            description="Cloud software subscription refund",
        ),
        settings=_settings(),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "positive_amount" in result.reasons


def test_zero_amount_routes_to_review() -> None:
    """Regression: a £0 professional services invoice was auto-approved."""
    result = process_invoice(
        _invoice(
            invoice_id="INV-ZERO-LEGAL",
            net_amount=0.0,
            vat_amount=0.0,
            gross_amount=0.0,
            description="Legal advisory services - no charge",
        ),
        settings=_settings(),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "positive_amount" in result.reasons


def test_professional_services_never_auto_approve(monkeypatch: object) -> None:
    """Professional services have max_auto_approve_gbp=0, so they always route to review."""

    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7600","confidence":0.95,"rationale":"legal services"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(
        _invoice(
            invoice_id="INV-LEGAL-100",
            net_amount=100.0,
            vat_amount=20.0,
            gross_amount=120.0,
            description="Legal advisory consultation services",
        ),
        settings=_settings(llm_provider="local", llm_base_url="http://127.0.0.1:9/v1"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "amount_limit" in result.reasons


def test_approval_basis_invalid_amount() -> None:
    assert approval_basis("review", ["positive_amount"]) == "blocked_invalid_amount"


def test_approval_basis_amount_limit() -> None:
    assert approval_basis("review", ["amount_limit"]) == "blocked_amount_limit"
