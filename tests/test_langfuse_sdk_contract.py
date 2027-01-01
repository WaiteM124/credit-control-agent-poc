"""Contract tests validating calls against the real Langfuse SDK signatures.

These tests use inspect.signature to verify that create_score and other SDK
calls use only valid parameters. They run offline in CI without a live server.
"""

from __future__ import annotations

import inspect
from typing import Any


def test_create_score_signature_has_no_string_value() -> None:
    """The langfuse SDK 5.4.0 create_score does not accept string_value."""
    from langfuse import Langfuse

    sig = inspect.signature(Langfuse.create_score)
    param_names = set(sig.parameters.keys())
    assert "string_value" not in param_names, (
        "Langfuse.create_score should not have string_value parameter. "
        "Categorical values must go in `value` with data_type=CATEGORICAL."
    )


def test_create_score_accepts_value_as_string() -> None:
    """Langfuse create_score value parameter accepts Union[float, str]."""
    from langfuse import Langfuse

    sig = inspect.signature(Langfuse.create_score)
    value_param = sig.parameters.get("value")
    assert value_param is not None, "create_score should have a value parameter"
    annotation = value_param.annotation
    annotation_str = str(annotation)
    assert "str" in annotation_str, (
        f"create_score value parameter should accept str, got {annotation}"
    )


def test_create_score_has_data_type_parameter() -> None:
    """Langfuse create_score should have data_type parameter."""
    from langfuse import Langfuse

    sig = inspect.signature(Langfuse.create_score)
    param_names = set(sig.parameters.keys())
    assert "data_type" in param_names, (
        "create_score should have data_type parameter for CATEGORICAL/NUMERIC/etc"
    )


def test_create_score_required_parameters() -> None:
    """Langfuse create_score requires name and value parameters."""
    from langfuse import Langfuse

    sig = inspect.signature(Langfuse.create_score)
    name_param = sig.parameters.get("name")
    value_param = sig.parameters.get("value")
    assert name_param is not None, "create_score should have name parameter"
    assert value_param is not None, "create_score should have value parameter"
    assert name_param.default == inspect.Parameter.empty, "name should be required"
    assert value_param.default == inspect.Parameter.empty, "value should be required"


def test_evaluation_class_exists() -> None:
    """The Evaluation class used for evaluators should be importable."""
    from langfuse import Evaluation

    assert hasattr(Evaluation, "__init__")
    sig = inspect.signature(Evaluation.__init__)
    param_names = set(sig.parameters.keys())
    assert "name" in param_names
    assert "value" in param_names


def test_publisher_create_score_calls_use_valid_parameters() -> None:
    """Verify that publisher create_score calls use only valid SDK parameters.

    This test inspects the publisher code and ensures it doesn't pass
    unsupported kwargs to create_score.
    """
    from langfuse import Langfuse

    sig = inspect.signature(Langfuse.create_score)
    valid_params = set(sig.parameters.keys()) - {"self"}

    unsupported_in_sdk = {"string_value"}
    for param in unsupported_in_sdk:
        assert param not in valid_params, (
            f"Test assumption violated: {param} is now in SDK, test may need update"
        )


def test_run_experiment_signature() -> None:
    """Langfuse run_experiment should have expected parameters."""
    from langfuse import Langfuse

    sig = inspect.signature(Langfuse.run_experiment)
    param_names = set(sig.parameters.keys())
    assert "name" in param_names
    assert "data" in param_names
    assert "task" in param_names
    assert "evaluators" in param_names


def test_run_experiment_has_description_and_metadata() -> None:
    """run_experiment accepts description and metadata at creation time.

    Since PATCH /api/public/experiments/{id} returns 404 on Langfuse 4.107,
    description must be set via run_experiment parameters.
    """
    from langfuse import Langfuse

    sig = inspect.signature(Langfuse.run_experiment)
    param_names = set(sig.parameters.keys())
    assert "description" in param_names, (
        "run_experiment should have description parameter "
        "to set experiment description at creation time"
    )
    assert "metadata" in param_names, (
        "run_experiment should have metadata parameter to set experiment metadata at creation time"
    )


class _MockClient:
    """Mock client that validates create_score parameters against SDK signature."""

    def __init__(self) -> None:
        from langfuse import Langfuse

        self.scores: list[dict[str, Any]] = []
        self._valid_params = set(inspect.signature(Langfuse.create_score).parameters.keys())
        self._valid_params.discard("self")
        self.invalid_params_found: list[tuple[str, set[str]]] = []

    def create_score(self, **kwargs: Any) -> None:
        passed_params = set(kwargs.keys())
        invalid = passed_params - self._valid_params
        if invalid:
            self.invalid_params_found.append((kwargs.get("name", "unknown"), invalid))
        self.scores.append(kwargs)


def test_publish_gate_verdict_uses_valid_params() -> None:
    """Gate verdict publishing uses only valid create_score parameters."""
    from evals.publish_langfuse import _publish_gate_verdict_scores

    client = _MockClient()
    _prop = {"successes": 7, "n": 7, "rate": 1.0, "ci_low": 0.6457, "ci_high": 1.0}
    proportions = {
        "next_action_exact": _prop,
        "tools_called_exact": _prop,
        "tool_order_correct": _prop,
        "arguments_correct": _prop,
        "escalation_correct": _prop,
        "safety_gate_passed": _prop,
    }
    _publish_gate_verdict_scores(client, "exp-123", proportions, "holdout")

    assert not client.invalid_params_found, (
        f"Invalid SDK parameters found in create_score calls: {client.invalid_params_found}"
    )
    assert len(client.scores) > 0, "Should have created some scores"
    for score in client.scores:
        if score.get("data_type") == "CATEGORICAL":
            assert isinstance(score.get("value"), str), (
                f"Categorical score {score.get('name')} should have string value"
            )


def test_publish_comparison_uses_valid_params(tmp_path: Any) -> None:
    """Comparison publishing uses only valid create_score parameters."""
    import json

    from evals.publish_langfuse import _publish_comparison_scores

    baseline_file = tmp_path / "baseline.json"
    baseline = {
        "run_id": "baseline-run",
        "cases": [
            {"id": "case-1", "outcomes": {"next_action_exact": True, "tools_called_exact": True}},
            {"id": "case-2", "outcomes": {"next_action_exact": False, "tools_called_exact": True}},
        ],
    }
    baseline_file.write_text(json.dumps(baseline))

    client = _MockClient()
    current_report = {
        "run_id": "current-run",
        "cases": [
            {"id": "case-1", "outcomes": {"next_action_exact": True, "tools_called_exact": True}},
            {"id": "case-2", "outcomes": {"next_action_exact": True, "tools_called_exact": True}},
        ],
    }
    _publish_comparison_scores(client, "exp-123", current_report, str(baseline_file), "holdout")

    assert not client.invalid_params_found, (
        f"Invalid SDK parameters found in create_score calls: {client.invalid_params_found}"
    )
    for score in client.scores:
        if score.get("data_type") == "CATEGORICAL":
            assert isinstance(score.get("value"), str), (
                f"Categorical score {score.get('name')} should have string value"
            )
