"""Tests for the credit control agent pipeline."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _local_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("LLM_PROVIDER", "offline")


def test_pipeline_processes_routine_case() -> None:
    """Pipeline processes a routine first chaser case."""
    from app.creditcontrol.pipeline import process_case_payload
    from app.settings import Settings
    from app.tracing import NoOpTracer

    settings = Settings(_env_file=None, app_env="local", llm_provider="offline")
    tracer = NoOpTracer()

    payload = {
        "case_id": "test-001",
        "customer_id": "CUST-0001",
        "case_type": "creditcontrol",
    }
    result = process_case_payload(payload, settings=settings, tracer=tracer)

    assert result.case_id == "test-001"
    assert result.customer_id == "CUST-0001"
    assert result.next_action in (
        "propose_chaser",
        "no_action",
        "escalate_to_human",
        "log_dispute",
        "propose_payment_plan",
        "propose_account_stop",
    )
    assert result.safety_gate_passed is True


def test_pipeline_missing_customer_escalates() -> None:
    """Pipeline escalates when customer is missing."""
    from app.creditcontrol.pipeline import process_case_payload
    from app.settings import Settings
    from app.tracing import NoOpTracer

    settings = Settings(_env_file=None, app_env="local", llm_provider="offline")
    tracer = NoOpTracer()

    payload = {
        "case_id": "test-missing",
        "customer_id": "",
    }
    result = process_case_payload(payload, settings=settings, tracer=tracer)

    assert result.next_action == "escalate_to_human"
    assert result.review_required is True


def test_tools_called_are_recorded() -> None:
    """Pipeline records the tools that were called."""
    from app.creditcontrol.pipeline import process_case_payload
    from app.settings import Settings
    from app.tracing import NoOpTracer

    settings = Settings(_env_file=None, app_env="local", llm_provider="offline")
    tracer = NoOpTracer()

    payload = {
        "case_id": "test-tools",
        "customer_id": "CUST-0001",
    }
    result = process_case_payload(payload, settings=settings, tracer=tracer)

    assert isinstance(result.tools_called, list)
    # At minimum should call get_customer
    if result.next_action != "escalate_to_human":
        assert "get_customer" in result.tools_called
