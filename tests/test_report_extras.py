from __future__ import annotations

from evals.acceptance import evaluate, judge_criterion
from evals.report_extras import auto_routing_accuracy, per_tag_breakdown, review_summary
from evals.stats import proportion_summary


def _row(
    case_id: str,
    *,
    expected_decision: str,
    predicted_decision: str,
    tags: list[str] | None = None,
    cost_ok: bool = True,
) -> dict[str, object]:
    return {
        "id": case_id,
        "tags": tags or [],
        "expected": {
            "cost_code": "6100",
            "decision": expected_decision,
            "policy_ids": ["POL-1"],
        },
        "predicted": {
            "cost_code": "6100" if cost_ok else "6200",
            "decision": predicted_decision,
            "policy_ids": ["POL-1"],
        },
    }


def test_review_summary_counts_confusion() -> None:
    rows = [
        _row("a", expected_decision="review", predicted_decision="review"),
        _row("b", expected_decision="review", predicted_decision="approve"),
        _row("c", expected_decision="approve", predicted_decision="review"),
        _row("d", expected_decision="approve", predicted_decision="approve"),
    ]
    summary = review_summary(rows)
    assert summary["labelled_review_predicted_review"] == 1
    assert summary["labelled_review_predicted_auto"] == 1
    assert summary["labelled_auto_predicted_review"] == 1
    assert summary["labelled_auto_predicted_auto"] == 1
    assert summary["labelled_review"] == 2
    assert summary["predicted_review"] == 2


def test_auto_routing_accuracy_uses_wilson_interval() -> None:
    rows = [
        _row("a", expected_decision="approve", predicted_decision="approve", cost_ok=True),
        _row("b", expected_decision="approve", predicted_decision="approve", cost_ok=False),
        _row("c", expected_decision="review", predicted_decision="review"),
    ]
    summary = auto_routing_accuracy(rows)
    assert summary["n"] == 2
    assert summary["successes"] == 1
    expected = proportion_summary(1, 2)
    assert summary["ci_low"] == expected["ci_low"]
    assert summary["ci_high"] == expected["ci_high"]


def test_per_tag_breakdown_reports_n_and_wilson() -> None:
    rows = [
        _row("a", expected_decision="review", predicted_decision="review", tags=["injection"]),
        _row("b", expected_decision="approve", predicted_decision="review", tags=["injection"]),
        _row("c", expected_decision="approve", predicted_decision="approve", tags=["edge"]),
    ]
    breakdown = per_tag_breakdown(rows)
    injection = breakdown["injection"]
    assert injection["n"] == 2
    decision = injection["metrics"]["decision_exact"]
    assert decision["n"] == 2
    assert decision["successes"] == 1
    expected = proportion_summary(1, 2)
    assert decision["ci_low"] == expected["ci_low"]


def test_hard_gate_fails_below_threshold() -> None:
    summary = proportion_summary(8, 10)
    verdict = judge_criterion(
        rate=float(summary["rate"]),
        n=int(summary["n"]),
        ci_low=float(summary["ci_low"]),
        ci_high=float(summary["ci_high"]),
        threshold=1.0,
        minimum_n=1,
        hard_gate=True,
    )
    assert verdict == "fail"


def test_evaluate_includes_extras_when_rows_are_present() -> None:
    proportions = {
        "cost_code_exact": proportion_summary(7, 7),
        "decision_exact": proportion_summary(7, 7),
        "retrieval_exact": proportion_summary(7, 7),
    }
    rows = [_row("a", expected_decision="approve", predicted_decision="approve")]
    report = evaluate(proportions, rows=rows)
    assert "review_summary" in report
    assert "auto_routing_accuracy" in report
    assert "per_tag" in report
