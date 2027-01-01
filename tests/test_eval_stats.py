import math

import pytest
from evals.compare_runs import compare_reports
from evals.run_offline import render_markdown, threshold_warnings
from evals.stats import (
    VERDICT_BETTER,
    VERDICT_INDISTINGUISHABLE,
    VERDICT_WORSE,
    compare_metric,
    interval_spans_threshold,
    mcnemar_exact_p,
    minimum_sample_size,
    paired_verdict,
    proportion_summary,
    sample_size_table,
    wilson_interval,
)


def test_wilson_19_of_21_matches_known_interval() -> None:
    low, high = wilson_interval(19, 21)
    assert low == pytest.approx(0.7108586092608176)
    assert high == pytest.approx(0.9734812325619255)
    assert 0.71 <= low <= 0.72
    assert 0.97 <= high <= 0.98


def test_wilson_20_of_21_matches_known_interval() -> None:
    low, high = wilson_interval(20, 21)
    assert low == pytest.approx(0.7733063992587743)
    assert high == pytest.approx(0.9915440121901737)
    assert 0.77 <= low <= 0.78
    assert 0.99 <= high <= 1.0


def test_wilson_rejects_impossible_counts() -> None:
    with pytest.raises(ValueError):
        wilson_interval(1, 0)
    with pytest.raises(ValueError):
        wilson_interval(5, 4)


def test_proportion_summary_reports_n() -> None:
    summary = proportion_summary(19, 21)
    assert summary["n"] == 21
    assert summary["successes"] == 19
    assert summary["rate"] == pytest.approx(19 / 21)


def test_perfect_score_interval_spans_threshold_of_one() -> None:
    low, high = wilson_interval(21, 21)
    assert low < 1.0
    assert high == pytest.approx(1.0)
    assert interval_spans_threshold(low, high, 1.0)


def test_threshold_warning_when_interval_spans_baseline() -> None:
    proportions = {"next_action_exact": proportion_summary(21, 21)}
    warnings = threshold_warnings(proportions, {"next_action_exact": 1.0})
    assert len(warnings) == 1
    assert "spans threshold" in warnings[0]
    assert "n=21" in warnings[0]


def test_markdown_report_includes_interval_and_n() -> None:
    text = render_markdown(
        proportions={
            "next_action_exact": proportion_summary(19, 21),
            "tools_called_exact": proportion_summary(19, 21),
            "safety_gate_passed": proportion_summary(19, 21),
        },
        baseline={"next_action_exact": 1.0},
        warnings=[],
        note="Offline scores are not real model quality.",
    )
    assert "0.7109-0.9735" in text
    assert "| 21 |" in text


def test_mcnemar_exact_known_discordant_counts() -> None:
    # Two-sided binomial tail for 1 success in 10 trials at p=0.5.
    expected = 2 * (math.comb(10, 0) + math.comb(10, 1)) / (2**10)
    assert mcnemar_exact_p(1, 9) == pytest.approx(expected)
    assert mcnemar_exact_p(0, 0) == 1.0


def test_paired_verdicts() -> None:
    assert paired_verdict(9, 1) == VERDICT_BETTER
    assert paired_verdict(1, 9) == VERDICT_WORSE
    assert paired_verdict(3, 2) == VERDICT_INDISTINGUISHABLE
    assert paired_verdict(0, 0) == VERDICT_INDISTINGUISHABLE


def test_compare_metric_counts_fixed_and_broken() -> None:
    first = [False, True, True, False]
    second = [True, False, True, False]
    result = compare_metric(first, second)
    assert result["fixed"] == 1
    assert result["broken"] == 1
    assert result["both_right"] == 1
    assert result["both_wrong"] == 1
    assert result["verdict"] == VERDICT_INDISTINGUISHABLE


def test_compare_reports_requires_shared_cases() -> None:
    left = {
        "run_id": "a",
        "cases": [
            {
                "id": "one",
                "outcomes": {
                    "next_action_exact": True,
                    "tools_called_exact": True,
                    "safety_gate_passed": True,
                },
            }
        ],
    }
    right = {
        "run_id": "b",
        "cases": [
            {
                "id": "two",
                "outcomes": {
                    "next_action_exact": True,
                    "tools_called_exact": False,
                    "safety_gate_passed": True,
                },
            }
        ],
    }
    with pytest.raises(ValueError, match="share no cases"):
        compare_reports(left, right)


def test_compare_reports_uses_shared_case_intersection() -> None:
    def case(case_id: str, action_ok: bool) -> dict[str, object]:
        return {
            "id": case_id,
            "outcomes": {
                "next_action_exact": action_ok,
                "tools_called_exact": True,
                "safety_gate_passed": True,
            },
        }

    left = {"run_id": "full", "cases": [case("shared", False), case("only-a", True)]}
    right = {"run_id": "subset", "cases": [case("shared", True), case("only-b", False)]}
    report = compare_reports(left, right)
    assert report["n_shared"] == 1
    assert report["n_excluded_from_a"] == 1
    assert report["n_excluded_from_b"] == 1
    assert report["excluded_from_a"] == ["only-b"]
    assert report["excluded_from_b"] == ["only-a"]
    assert report["metrics"]["next_action_exact"]["fixed"] == 1


def test_compare_reports_verdict_for_second_run() -> None:
    def case(case_id: str, action_ok: bool) -> dict[str, object]:
        return {
            "id": case_id,
            "outcomes": {
                "next_action_exact": action_ok,
                "tools_called_exact": True,
                "safety_gate_passed": True,
            },
        }

    left = {"run_id": "a", "cases": [case(f"c{i}", False) for i in range(10)]}
    right_cases = [case(f"c{i}", True) for i in range(9)]
    right_cases.append(case("c9", False))
    report = compare_reports(left, {"run_id": "b", "cases": right_cases})
    action = report["metrics"]["next_action_exact"]
    assert action["fixed"] == 9
    assert action["broken"] == 0
    assert action["both_wrong"] == 1
    assert action["verdict"] == VERDICT_BETTER
    assert report["metrics"]["tools_called_exact"]["verdict"] == VERDICT_INDISTINGUISHABLE


def test_sample_size_table_at_p_0_9() -> None:
    rows = sample_size_table()
    assert [row["n"] for row in rows] == [139, 385, 865]
    assert minimum_sample_size(0.05) == 139
    assert minimum_sample_size(0.03) == 385
    assert minimum_sample_size(0.02) == 865


def test_plain_english_summary_format() -> None:
    from evals.stats import plain_english_summary

    summary = plain_english_summary("Cost code accuracy", 7, 7)
    assert "Cost code accuracy: 7/7 correct (100.0%)" in summary
    assert "95% confidence interval:" in summary
    assert "The true accuracy probably lies in this range." in summary


def test_plain_english_summary_partial_success() -> None:
    from evals.stats import plain_english_summary

    summary = plain_english_summary("Decision accuracy", 19, 21)
    assert "Decision accuracy: 19/21 correct (90.5%)" in summary
    assert "95% confidence interval: 71.1%-97.3%." in summary


def test_experiment_summary_text_includes_all_metrics() -> None:
    from evals.stats import experiment_summary_text

    proportions = {
        "next_action_exact": {"successes": 7, "n": 7, "ci_low": 0.6457, "ci_high": 1.0},
        "tools_called_exact": {"successes": 6, "n": 7, "ci_low": 0.5367, "ci_high": 0.9633},
    }
    text = experiment_summary_text(proportions)
    assert "Next Action Exact" in text
    assert "Tools Called Exact" in text
    assert "7/7 correct" in text
    assert "6/7 correct" in text


def test_experiment_summary_text_with_labels() -> None:
    from evals.stats import experiment_summary_text

    proportions = {"next_action_exact": {"successes": 7, "n": 7, "ci_low": 0.6457, "ci_high": 1.0}}
    labels = {"next_action_exact": "Proposed action matched the expected action"}
    text = experiment_summary_text(proportions, labels)
    assert "Proposed action matched the expected action: 7/7 correct" in text
