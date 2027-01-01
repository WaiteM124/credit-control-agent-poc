"""Tests for eval publish score payloads and gate verdicts."""

from __future__ import annotations

from typing import Any

import pytest
from evals.publish_langfuse import (
    GATE_VERDICT_VALUES,
    MCNEMAR_VERDICT_VALUES,
    METRIC_LABELS,
    ComparisonError,
    _publish_comparison_scores,
    _publish_gate_verdict_scores,
    _publish_samples_needed_scores,
    _publish_subset_scores,
    subset_run_scores,
)
from evals.stats import plain_english_summary, proportion_summary


def test_metric_labels_cover_standard_metrics() -> None:
    # Credit control domain metrics
    assert "next_action_exact" in METRIC_LABELS
    assert "tools_called_exact" in METRIC_LABELS
    assert "safety_gate_passed" in METRIC_LABELS


def test_gate_verdict_values_are_correct() -> None:
    assert GATE_VERDICT_VALUES["pass"] == 1
    assert GATE_VERDICT_VALUES["fail"] == -1
    assert GATE_VERDICT_VALUES["inconclusive"] == 0


def test_plain_english_comment_matches_expected_format() -> None:
    comment = plain_english_summary(
        METRIC_LABELS["next_action_exact"],
        successes=7,
        n=7,
    )
    assert "7/7 correct (100.0%)" in comment
    assert "95% confidence interval:" in comment
    assert "The true accuracy probably lies in this range." in comment


def test_wilson_score_metadata_has_required_fields() -> None:
    summary = proportion_summary(7, 7)
    required = {"successes", "n", "rate", "ci_low", "ci_high", "level"}
    assert required.issubset(summary.keys())


class _MockEvaluation:
    def __init__(self, name: str, value: float) -> None:
        self.name = name
        self.value = value


class _MockItemResult:
    def __init__(self, evaluations: list[_MockEvaluation]) -> None:
        self.evaluations = evaluations


def test_subset_run_scores_counts_per_metric() -> None:
    items = [
        _MockItemResult([_MockEvaluation("next_action_exact", 1.0)]),
        _MockItemResult([_MockEvaluation("next_action_exact", 1.0)]),
        _MockItemResult([_MockEvaluation("next_action_exact", 0.0)]),
        _MockItemResult([_MockEvaluation("tools_called_exact", 1.0)]),
    ]
    scores = subset_run_scores(items, ("next_action_exact", "tools_called_exact"))
    by_metric = dict(scores)
    assert by_metric["next_action_exact"]["successes"] == 2
    assert by_metric["next_action_exact"]["n"] == 3
    assert by_metric["tools_called_exact"]["successes"] == 1
    assert by_metric["tools_called_exact"]["n"] == 1


class _MockClient:
    def __init__(self) -> None:
        self.scores: list[dict[str, Any]] = []

    def create_score(self, **kwargs: Any) -> None:
        self.scores.append(kwargs)


def test_publish_gate_verdict_scores_creates_expected_scores() -> None:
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

    score_names = [s["name"] for s in client.scores]
    assert "gate_overall" in score_names
    assert "gate_next-action-exact" in score_names
    assert "gate_safety-gate-hard" in score_names
    gate_score = next(s for s in client.scores if s["name"] == "gate_next-action-exact")
    assert "threshold" in gate_score["metadata"]


def test_gate_verdict_comment_format() -> None:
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

    overall = next(s for s in client.scores if s["name"] == "gate_overall")
    assert "Overall acceptance verdict:" in overall["comment"]
    assert overall["data_type"] == "CATEGORICAL"


def test_mcnemar_verdict_values_are_correct() -> None:
    assert MCNEMAR_VERDICT_VALUES["better"] == 1
    assert MCNEMAR_VERDICT_VALUES["worse"] == -1
    assert MCNEMAR_VERDICT_VALUES["not distinguishable at this sample size"] == 0


def test_publish_subset_scores_creates_expected_scores() -> None:
    client = _MockClient()
    rows = [
        {
            "expected": {"next_action": "send_chaser"},
            "predicted": {"next_action": "send_chaser"},
            "tags": ["edge"],
        },
        {
            "expected": {"next_action": "send_chaser"},
            "predicted": {"next_action": "send_chaser"},
            "tags": ["edge"],
        },
        {
            "expected": {"next_action": "escalate_to_human"},
            "predicted": {"next_action": "escalate_to_human"},
            "tags": [],
        },
    ]
    _publish_subset_scores(client, "exp-123", rows, "holdout")

    score_names = [s["name"] for s in client.scores]
    assert any("subset_edge" in name for name in score_names)


def test_subset_score_comment_format() -> None:
    client = _MockClient()
    rows = [
        {
            "expected": {"next_action": "send_chaser"},
            "predicted": {"next_action": "send_chaser"},
            "tags": ["edge"],
        },
        {
            "expected": {"next_action": "send_chaser"},
            "predicted": {"next_action": "send_chaser"},
            "tags": ["edge"],
        },
    ]
    _publish_subset_scores(client, "exp-123", rows, "holdout")

    subset_scores = [
        s
        for s in client.scores
        if "subset_edge" in s["name"] and "_n" not in s["name"] and "_ci" not in s["name"]
    ]
    if subset_scores:
        comment = subset_scores[0]["comment"].lower()
        assert "subset" in comment or "edge" in comment


def test_publish_comparison_scores_creates_expected_scores(tmp_path: Any) -> None:
    import json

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

    score_names = [s["name"] for s in client.scores]
    assert "compare_next_action_exact" in score_names
    compare_score = next(s for s in client.scores if s["name"] == "compare_next_action_exact")
    assert "p_value" in compare_score["metadata"]
    assert "fixed" in compare_score["metadata"]
    assert "broken" in compare_score["metadata"]


def test_comparison_verdict_comment_format(tmp_path: Any) -> None:
    import json

    baseline_file = tmp_path / "baseline.json"
    baseline = {
        "run_id": "baseline-run",
        "cases": [
            {"id": "case-1", "outcomes": {"next_action_exact": False, "tools_called_exact": True}},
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

    verdict_scores = [s for s in client.scores if s["name"] == "compare_next_action_exact"]
    assert len(verdict_scores) == 1
    assert "McNemar" in verdict_scores[0]["comment"]
    assert verdict_scores[0]["data_type"] == "CATEGORICAL"


def test_publish_samples_needed_creates_per_metric_scores() -> None:
    client = _MockClient()
    proportions = {
        "next_action_exact": {
            "successes": 85,
            "n": 100,
            "rate": 0.85,
            "ci_low": 0.77,
            "ci_high": 0.91,
        },
        "tools_called_exact": {
            "successes": 100,
            "n": 100,
            "rate": 1.0,
            "ci_low": 0.96,
            "ci_high": 1.0,
        },
    }
    per_tag: dict[str, Any] = {}
    acceptance = {
        "criteria": [
            {"metric": "next_action_exact", "threshold": 0.8},
            {"metric": "tools_called_exact", "threshold": 0.9},
        ]
    }
    _publish_samples_needed_scores(client, "exp-123", proportions, per_tag, acceptance, "holdout")

    score_names = [s["name"] for s in client.scores]
    assert "samples_needed_next_action_exact" in score_names
    assert "samples_needed_tools_called_exact" in score_names


def test_publish_samples_needed_zero_when_already_decisive() -> None:
    client = _MockClient()
    proportions = {
        "next_action_exact": {
            "successes": 95,
            "n": 100,
            "rate": 0.95,
            "ci_low": 0.89,
            "ci_high": 0.98,
        },
    }
    per_tag: dict[str, Any] = {}
    acceptance = {"criteria": [{"metric": "next_action_exact", "threshold": 0.85}]}
    _publish_samples_needed_scores(client, "exp-123", proportions, per_tag, acceptance, "holdout")

    score = next(s for s in client.scores if s["name"] == "samples_needed_next_action_exact")
    assert score["value"] == 0
    assert "already decisive" in score["comment"].lower()


def test_publish_samples_needed_positive_when_inconclusive() -> None:
    client = _MockClient()
    proportions = {
        "next_action_exact": {
            "successes": 87,
            "n": 100,
            "rate": 0.87,
            "ci_low": 0.79,
            "ci_high": 0.93,
        },
    }
    per_tag: dict[str, Any] = {}
    acceptance = {"criteria": [{"metric": "next_action_exact", "threshold": 0.85}]}
    _publish_samples_needed_scores(client, "exp-123", proportions, per_tag, acceptance, "holdout")

    score = next(s for s in client.scores if s["name"] == "samples_needed_next_action_exact")
    assert score["value"] > 0
    assert "extra_needed" in score["metadata"]
    assert score["metadata"]["direction"] in ("pass", "fail", "unreachable")


def test_publish_samples_needed_negative_one_when_unreachable() -> None:
    client = _MockClient()
    proportions = {
        "next_action_exact": {
            "successes": 85,
            "n": 100,
            "rate": 0.85,
            "ci_low": 0.77,
            "ci_high": 0.91,
        },
    }
    per_tag: dict[str, Any] = {}
    acceptance = {"criteria": [{"metric": "next_action_exact", "threshold": 0.85}]}
    _publish_samples_needed_scores(client, "exp-123", proportions, per_tag, acceptance, "holdout")

    score = next(s for s in client.scores if s["name"] == "samples_needed_next_action_exact")
    assert score["value"] == -1
    assert score["metadata"]["direction"] == "unreachable"
    assert "unreachable" in score["comment"].lower()


def test_publish_samples_needed_creates_subset_scores() -> None:
    client = _MockClient()
    proportions = {
        "next_action_exact": {
            "successes": 85,
            "n": 100,
            "rate": 0.85,
            "ci_low": 0.77,
            "ci_high": 0.91,
        },
    }
    per_tag: dict[str, Any] = {
        "edge": {
            "n": 20,
            "metrics": {
                "next_action_exact": {
                    "successes": 18,
                    "n": 20,
                    "rate": 0.9,
                    "ci_low": 0.7,
                    "ci_high": 0.98,
                },
            },
        },
    }
    acceptance = {"criteria": [{"metric": "next_action_exact", "threshold": 0.85}]}
    _publish_samples_needed_scores(client, "exp-123", proportions, per_tag, acceptance, "holdout")

    score_names = [s["name"] for s in client.scores]
    assert "samples_needed_edge_next_action_exact" in score_names

    subset_score = next(
        s for s in client.scores if s["name"] == "samples_needed_edge_next_action_exact"
    )
    assert subset_score["metadata"]["tag"] == "edge"
    assert subset_score["metadata"]["metric"] == "next_action_exact"


def test_publish_samples_needed_metadata_has_required_fields() -> None:
    client = _MockClient()
    proportions = {
        "next_action_exact": {
            "successes": 85,
            "n": 100,
            "rate": 0.85,
            "ci_low": 0.77,
            "ci_high": 0.91,
        },
    }
    per_tag: dict[str, Any] = {}
    acceptance = {"criteria": [{"metric": "next_action_exact", "threshold": 0.8}]}
    _publish_samples_needed_scores(client, "exp-123", proportions, per_tag, acceptance, "holdout")

    score = next(s for s in client.scores if s["name"] == "samples_needed_next_action_exact")
    required_metadata = {
        "metric",
        "threshold",
        "n",
        "successes",
        "rate",
        "direction",
        "current_verdict",
        "split",
    }
    assert required_metadata.issubset(score["metadata"].keys())


def test_comparison_error_raised_on_missing_baseline(tmp_path: Any) -> None:
    """ComparisonError is raised when baseline file does not exist."""
    client = _MockClient()
    current_report = {"run_id": "current", "cases": []}
    missing_file = str(tmp_path / "does-not-exist.json")
    with pytest.raises(ComparisonError, match="Comparison failed"):
        _publish_comparison_scores(client, "exp-123", current_report, missing_file, "holdout")
