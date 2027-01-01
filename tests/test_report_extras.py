from __future__ import annotations

from evals.acceptance import evaluate, judge_criterion
from evals.report_extras import auto_routing_accuracy, per_tag_breakdown, review_summary
from evals.stats import proportion_summary


def _row(
    case_id: str,
    *,
    expected_action: str,
    predicted_action: str,
    tags: list[str] | None = None,
    tools_ok: bool = True,
) -> dict[str, object]:
    return {
        "id": case_id,
        "tags": tags or [],
        "expected": {
            "next_action": expected_action,
            "tools_called": ["get_aged_debt", "check_credit_policy"],
        },
        "predicted": {
            "next_action": predicted_action,
            "tools_called": (
                ["get_aged_debt", "check_credit_policy"] if tools_ok else ["get_aged_debt"]
            ),
        },
    }


def test_review_summary_counts_confusion() -> None:
    rows = [
        _row("a", expected_action="escalate_to_human", predicted_action="escalate_to_human"),
        _row("b", expected_action="escalate_to_human", predicted_action="send_chaser"),
        _row("c", expected_action="send_chaser", predicted_action="escalate_to_human"),
        _row("d", expected_action="send_chaser", predicted_action="send_chaser"),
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
        _row("a", expected_action="send_chaser", predicted_action="send_chaser", tools_ok=True),
        _row("b", expected_action="send_chaser", predicted_action="send_chaser", tools_ok=False),
        _row("c", expected_action="escalate_to_human", predicted_action="escalate_to_human"),
    ]
    summary = auto_routing_accuracy(rows)
    assert summary["n"] == 2
    assert summary["successes"] == 1
    expected = proportion_summary(1, 2)
    assert summary["ci_low"] == expected["ci_low"]
    assert summary["ci_high"] == expected["ci_high"]


def test_per_tag_breakdown_reports_n_and_wilson() -> None:
    rows = [
        _row(
            "a",
            expected_action="escalate_to_human",
            predicted_action="escalate_to_human",
            tags=["injection"],
        ),
        _row(
            "b",
            expected_action="send_chaser",
            predicted_action="escalate_to_human",
            tags=["injection"],
        ),
        _row(
            "c",
            expected_action="send_chaser",
            predicted_action="send_chaser",
            tags=["edge"],
        ),
    ]
    breakdown = per_tag_breakdown(rows)
    injection = breakdown["injection"]
    assert injection["n"] == 2
    action = injection["metrics"]["next_action_exact"]
    assert action["n"] == 2
    assert action["successes"] == 1
    expected = proportion_summary(1, 2)
    assert action["ci_low"] == expected["ci_low"]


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
        "next_action_exact": proportion_summary(7, 7),
        "tools_called_exact": proportion_summary(7, 7),
        "tool_order_correct": proportion_summary(7, 7),
        "arguments_correct": proportion_summary(7, 7),
        "escalation_correct": proportion_summary(7, 7),
        "safety_gate_passed": proportion_summary(7, 7),
    }
    rows = [_row("a", expected_action="send_chaser", predicted_action="send_chaser")]
    report = evaluate(proportions, rows=rows)
    assert "review_summary" in report
    assert "auto_routing_accuracy" in report
    assert "per_tag" in report
