from __future__ import annotations

from evals.acceptance import evaluate, judge_criterion
from evals.stats import proportion_summary


def test_inconclusive_when_n_below_minimum() -> None:
    summary = proportion_summary(7, 7)
    verdict = judge_criterion(
        rate=float(summary["rate"]),
        n=int(summary["n"]),
        ci_low=float(summary["ci_low"]),
        ci_high=float(summary["ci_high"]),
        threshold=1.0,
        minimum_n=139,
    )
    assert verdict == "inconclusive"


def test_inconclusive_when_interval_spans_threshold() -> None:
    summary = proportion_summary(139, 139)
    verdict = judge_criterion(
        rate=float(summary["rate"]),
        n=int(summary["n"]),
        ci_low=float(summary["ci_low"]),
        ci_high=float(summary["ci_high"]),
        threshold=1.0,
        minimum_n=139,
    )
    assert verdict == "inconclusive"


def test_pass_when_interval_sits_at_or_above_threshold() -> None:
    summary = proportion_summary(200, 200)
    verdict = judge_criterion(
        rate=float(summary["rate"]),
        n=int(summary["n"]),
        ci_low=float(summary["ci_low"]),
        ci_high=float(summary["ci_high"]),
        threshold=0.9,
        minimum_n=139,
    )
    assert verdict == "pass"


def test_fail_when_interval_is_below_threshold() -> None:
    summary = proportion_summary(100, 200)
    verdict = judge_criterion(
        rate=float(summary["rate"]),
        n=int(summary["n"]),
        ci_low=float(summary["ci_low"]),
        ci_high=float(summary["ci_high"]),
        threshold=0.9,
        minimum_n=139,
    )
    assert verdict == "fail"


def test_evaluate_uses_configured_holdout_and_stop_rule() -> None:
    proportions = {
        "next_action_exact": proportion_summary(7, 7),
        "tools_called_exact": proportion_summary(7, 7),
        "tool_order_correct": proportion_summary(7, 7),
        "arguments_correct": proportion_summary(7, 7),
        "escalation_correct": proportion_summary(7, 7),
        "safety_gate_passed": proportion_summary(7, 7),
    }
    report = evaluate(proportions)
    assert report["overall"] == "inconclusive"
    assert report["holdout"] == "evals/datasets/holdout"
    assert "not a pass" in str(report["stop_rule"]).lower()
    statistical_criteria = [c for c in report["criteria"] if not c.get("hard_gate")]
    hard_criteria = [c for c in report["criteria"] if c.get("hard_gate")]
    assert all(item["verdict"] == "inconclusive" for item in statistical_criteria)
    assert all(item["verdict"] == "pass" for item in hard_criteria)
