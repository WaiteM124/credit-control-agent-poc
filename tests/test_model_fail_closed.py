from app.invoice.llm import suggest_cost_code
from app.invoice.models import Invoice
from app.invoice.pipeline import process_invoice, process_invoice_payload
from app.settings import Settings
from app.tracing import NoOpTracer


def _settings(**kwargs: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "local",
        "llm_provider": "local",
        "llm_base_url": "http://127.0.0.1:9/v1",
    }
    values.update(kwargs)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def _invoice(**kwargs: object) -> Invoice:
    payload = {
        "invoice_id": "INV-M1",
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


def test_malformed_model_output_routes_to_review(monkeypatch: object) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return "not-json", 11, 4

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.decision == "review"
    assert "model_ok" in result.reasons


def test_model_error_routes_to_review(monkeypatch: object) -> None:
    def boom(**_kwargs: object) -> tuple[str, int | None, int | None]:
        raise RuntimeError("provider down")

    monkeypatch.setattr("app.invoice.llm._chat_completions", boom)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.decision == "review"
    assert result.suggestion.error is not None
    assert "model_ok" in result.reasons


def test_low_confidence_routes_to_review(monkeypatch: object) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":0.2,"rationale":"unsure"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.decision == "review"
    assert "confidence" in result.reasons


def test_missing_fields_route_to_review() -> None:
    result = process_invoice_payload(
        {
            "invoice_id": "INV-MISSING",
            "supplier_name": "Sample Soft Ltd",
            "invoice_date": "2026-06-01",
            "currency": "GBP",
            "net_amount": 50.0,
            "vat_amount": 10.0,
            "description": "Cloud software subscription",
        },
        settings=_settings(llm_provider="offline"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "invoice_schema" in result.reasons


def test_infinity_amount_routes_to_review() -> None:
    """Non-finite amounts fail schema validation and route to review."""
    result = process_invoice_payload(
        {
            "invoice_id": "INV-INF",
            "supplier_name": "Sample Soft Ltd",
            "invoice_date": "2026-06-01",
            "currency": "GBP",
            "net_amount": float("inf"),
            "vat_amount": 10.0,
            "gross_amount": float("inf"),
            "description": "Cloud software subscription",
        },
        settings=_settings(llm_provider="offline"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "invoice_schema" in result.reasons


def test_nan_amount_routes_to_review() -> None:
    """NaN amounts fail schema validation and route to review."""
    result = process_invoice_payload(
        {
            "invoice_id": "INV-NAN",
            "supplier_name": "Sample Soft Ltd",
            "invoice_date": "2026-06-01",
            "currency": "GBP",
            "net_amount": float("nan"),
            "vat_amount": 10.0,
            "gross_amount": 60.0,
            "description": "Cloud software subscription",
        },
        settings=_settings(llm_provider="offline"),
        tracer=NoOpTracer(),
    )
    assert result.decision == "review"
    assert "invoice_schema" in result.reasons


def test_mask_before_model_hides_bank_details() -> None:
    from app.invoice.pipeline import invoice_payload_for_model

    invoice = _invoice(
        supplier_email="billing@example.test",
        account_number="12345678",
        iban="GB82WEST12345698765432",
    )
    raw = invoice_payload_for_model(invoice, mask_before_model=False)
    masked = invoice_payload_for_model(invoice, mask_before_model=True)
    assert raw["supplier_email"] == "billing@example.test"
    assert "billing@example.test" not in str(masked)
    assert "12345678" not in str(masked)
    assert "GB82WEST12345698765432" not in str(masked)


def test_local_example_price_is_labelled(monkeypatch: object) -> None:
    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":0.9,"rationale":"software"}', 1000, 500

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    suggestion = suggest_cost_code(
        _invoice(),
        [],
        settings=_settings(
            local_example_price_gbp_per_1k_input=0.01,
            local_example_price_gbp_per_1k_output=0.02,
        ),
        prompt_text="unused",
        prompt_name="invoice_cost_code",
        prompt_version="1",
        prompt_label="local-fallback",
        used_fallback_prompt=True,
    )
    assert suggestion.input_tokens == 1000
    assert suggestion.output_tokens == 500
    assert suggestion.cost_gbp == 0.02
    assert suggestion.cost_label == "labelled-example-price-not-a-vendor-tariff"


def test_confidence_above_one_routes_to_review(monkeypatch: object) -> None:
    """Regression: confidence=95 (not normalised to 0.95) was accepted and led to approval."""

    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":95,"rationale":"software"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.decision == "review"
    assert result.suggestion.error is not None
    assert "0 and 1" in result.suggestion.error
    assert "model_ok" in result.reasons


def test_confidence_infinity_routes_to_review(monkeypatch: object) -> None:
    """Regression: infinity confidence was accepted."""

    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":"Infinity","rationale":"certain"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.decision == "review"
    assert result.suggestion.error is not None
    assert "finite" in result.suggestion.error.lower()
    assert "model_ok" in result.reasons


def test_confidence_boolean_true_routes_to_review(monkeypatch: object) -> None:
    """Regression: boolean true was accepted as confidence."""

    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":true,"rationale":"certain"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.decision == "review"
    assert result.suggestion.error is not None
    assert "boolean" in result.suggestion.error.lower()
    assert "model_ok" in result.reasons


def test_valid_confidence_at_boundary_accepted(monkeypatch: object) -> None:
    """Confidence values at 0.0 and 1.0 are valid."""

    def fake_chat_low(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":0.0,"rationale":"unsure"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat_low)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.suggestion.confidence == 0.0
    assert result.suggestion.error is None
    assert result.decision == "review"
    assert "confidence" in result.reasons

    def fake_chat_high(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":1.0,"rationale":"certain"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat_high)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.suggestion.confidence == 1.0
    assert result.suggestion.error is None


def test_confidence_negative_routes_to_review(monkeypatch: object) -> None:
    """Negative confidence is invalid."""

    def fake_chat(**_kwargs: object) -> tuple[str, int | None, int | None]:
        return '{"cost_code":"7200","confidence":-0.5,"rationale":"confused"}', 8, 6

    monkeypatch.setattr("app.invoice.llm._chat_completions", fake_chat)  # type: ignore[attr-defined]
    result = process_invoice(_invoice(), settings=_settings(), tracer=NoOpTracer())
    assert result.decision == "review"
    assert result.suggestion.error is not None
    assert "0 and 1" in result.suggestion.error
