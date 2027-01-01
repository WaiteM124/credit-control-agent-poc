"""Tests for domain adapter protocol and loading."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _local_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")


def test_load_adapter_returns_creditcontrol_adapter() -> None:
    """load_adapter returns the CreditControlAdapter."""
    from app.domains.protocol import load_adapter

    adapter = load_adapter()
    assert adapter is not None
    assert hasattr(adapter, "load_cases")
    assert hasattr(adapter, "metric_names")
    assert hasattr(adapter, "run_case")


def test_adapter_metric_names() -> None:
    """Adapter returns the expected metric names."""
    from app.domains.protocol import load_adapter

    adapter = load_adapter()
    metrics = adapter.metric_names()

    assert "next_action_exact" in metrics
    assert "tools_called_exact" in metrics
    assert "safety_gate_passed" in metrics
    assert "escalation_correct" in metrics


def test_adapter_observation_names() -> None:
    """Adapter returns root and generation observation names."""
    from app.domains.protocol import load_adapter

    adapter = load_adapter()
    root, generation = adapter.observation_names()

    assert root == "creditcontrol.process"
    assert generation == "agent.reason"


def test_adapter_prompt_name() -> None:
    """Adapter returns the correct prompt name."""
    from app.domains.protocol import load_adapter

    adapter = load_adapter()
    assert adapter.prompt_name() == "credit_control_agent"


def test_adapter_dataset_name() -> None:
    """Adapter returns the correct dataset name."""
    from app.domains.protocol import load_adapter

    adapter = load_adapter()
    assert adapter.dataset_name() == "credit-control-synthetic"


def test_adapter_load_cases_dev() -> None:
    """Adapter can load dev cases."""
    from app.domains.protocol import load_adapter

    adapter = load_adapter()
    cases = adapter.load_cases("dev")

    assert isinstance(cases, list)
    assert len(cases) > 0
    for case in cases:
        assert "id" in case
        assert "input" in case
        assert "expected" in case


def test_adapter_worsened_context_manager() -> None:
    """Adapter worsened context manager can be entered and exited."""
    from app.domains.protocol import load_adapter

    adapter = load_adapter()
    with adapter.worsened():
        pass  # Should not raise
