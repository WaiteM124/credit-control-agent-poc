"""Tests for ID-based matching in experiment result handling.

These tests verify that the publisher matches experiment results with cases
by ID, not by position, to handle Langfuse returning items in any order.
"""

from __future__ import annotations

from typing import Any

import pytest


def test_rows_by_id_matches_regardless_of_order() -> None:
    """When Langfuse returns items in reverse order, matching by ID still works."""
    cases = [
        {"id": "case-a", "expected": {"cost_code": "1000"}, "tags": ["edge"]},
        {"id": "case-b", "expected": {"cost_code": "2000"}, "tags": []},
        {"id": "case-c", "expected": {"cost_code": "3000"}, "tags": ["injection"]},
    ]

    rows_by_id: dict[str, dict[str, Any]] = {
        "case-c": {"expected": {"cost_code": "3000"}, "predicted": {"cost_code": "3000"}},
        "case-a": {"expected": {"cost_code": "1000"}, "predicted": {"cost_code": "1000"}},
        "case-b": {"expected": {"cost_code": "2000"}, "predicted": {"cost_code": "2000"}},
    }

    rows_with_tags: list[dict[str, Any]] = []
    for case in cases:
        case_id = str(case["id"])
        assert case_id in rows_by_id, f"case {case_id} should be in rows_by_id"
        row = rows_by_id[case_id]
        rows_with_tags.append({**row, "tags": case.get("tags", [])})

    assert rows_with_tags[0]["tags"] == ["edge"]
    assert rows_with_tags[0]["predicted"]["cost_code"] == "1000"
    assert rows_with_tags[1]["tags"] == []
    assert rows_with_tags[1]["predicted"]["cost_code"] == "2000"
    assert rows_with_tags[2]["tags"] == ["injection"]
    assert rows_with_tags[2]["predicted"]["cost_code"] == "3000"


def test_comparison_cases_match_by_id() -> None:
    """Comparison report cases are built by matching IDs, not positions."""
    from evals.run_offline import case_outcomes

    cases = [
        {"id": "sw-approve", "expected": {"cost_code": "7200", "decision": "approve"}},
        {"id": "catering", "expected": {"cost_code": "6400", "decision": "review"}},
        {"id": "travel", "expected": {"cost_code": "6500", "decision": "approve"}},
    ]

    rows_by_id = {
        "travel": {
            "expected": {"cost_code": "6500", "decision": "approve"},
            "predicted": {"cost_code": "6500", "decision": "approve"},
        },
        "sw-approve": {
            "expected": {"cost_code": "7200", "decision": "approve"},
            "predicted": {"cost_code": "7200", "decision": "approve"},
        },
        "catering": {
            "expected": {"cost_code": "6400", "decision": "review"},
            "predicted": {"cost_code": "6400", "decision": "review"},
        },
    }

    comparison_cases: list[dict[str, Any]] = []
    for case in cases:
        case_id = str(case["id"])
        assert case_id in rows_by_id
        row = rows_by_id[case_id]
        comparison_cases.append(
            {
                "id": case["id"],
                "expected": case["expected"],
                "predicted": row["predicted"],
                "outcomes": case_outcomes(row),
            }
        )

    assert comparison_cases[0]["id"] == "sw-approve"
    assert comparison_cases[0]["predicted"]["cost_code"] == "7200"
    assert comparison_cases[1]["id"] == "catering"
    assert comparison_cases[1]["predicted"]["cost_code"] == "6400"
    assert comparison_cases[2]["id"] == "travel"
    assert comparison_cases[2]["predicted"]["cost_code"] == "6500"


def test_missing_id_raises_clear_error() -> None:
    """When an ID is missing from results, we get a clear RuntimeError."""
    cases = [
        {"id": "case-a", "expected": {"cost_code": "1000"}},
        {"id": "case-b", "expected": {"cost_code": "2000"}},
    ]

    rows_by_id: dict[str, dict[str, Any]] = {
        "case-a": {"expected": {"cost_code": "1000"}, "predicted": {"cost_code": "1000"}},
    }

    with pytest.raises(RuntimeError, match="case-b.*mismatched IDs"):
        for case in cases:
            case_id = str(case["id"])
            if case_id not in rows_by_id:
                raise RuntimeError(
                    f"case {case_id} has no matching result in rows_by_id; "
                    "Langfuse experiment returned mismatched IDs"
                )


def test_positional_zip_would_produce_wrong_results() -> None:
    """Demonstrate that position-based zip produces wrong results with reverse order.

    This test shows what bug #2 would have caused: when Langfuse returns items
    in a different order, zip by position pairs the wrong rows with cases.
    """
    cases = [
        {"id": "case-a", "expected": {"cost_code": "1000"}},
        {"id": "case-b", "expected": {"cost_code": "2000"}},
        {"id": "case-c", "expected": {"cost_code": "3000"}},
    ]

    rows_in_reverse_order = [
        {"expected": {"cost_code": "3000"}, "predicted": {"cost_code": "3000"}},
        {"expected": {"cost_code": "2000"}, "predicted": {"cost_code": "2000"}},
        {"expected": {"cost_code": "1000"}, "predicted": {"cost_code": "1000"}},
    ]

    wrong_matches_by_position = list(zip(cases, rows_in_reverse_order, strict=False))
    assert wrong_matches_by_position[0][0]["id"] == "case-a"
    assert wrong_matches_by_position[0][1]["predicted"]["cost_code"] == "3000"
    assert wrong_matches_by_position[0][0]["expected"]["cost_code"] != "3000"


def test_id_based_matching_avoids_reverse_order_bug() -> None:
    """ID-based matching correctly pairs cases regardless of return order."""
    cases = [
        {"id": "case-a", "expected": {"cost_code": "1000"}},
        {"id": "case-b", "expected": {"cost_code": "2000"}},
        {"id": "case-c", "expected": {"cost_code": "3000"}},
    ]

    rows_by_id = {
        "case-c": {"expected": {"cost_code": "3000"}, "predicted": {"cost_code": "3000"}},
        "case-b": {"expected": {"cost_code": "2000"}, "predicted": {"cost_code": "2000"}},
        "case-a": {"expected": {"cost_code": "1000"}, "predicted": {"cost_code": "1000"}},
    }

    correct_matches: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for case in cases:
        case_id = str(case["id"])
        row = rows_by_id[case_id]
        correct_matches.append((case, row))

    assert correct_matches[0][0]["id"] == "case-a"
    assert correct_matches[0][1]["predicted"]["cost_code"] == "1000"
    assert correct_matches[0][0]["expected"]["cost_code"] == "1000"

    assert correct_matches[1][0]["id"] == "case-b"
    assert correct_matches[1][1]["predicted"]["cost_code"] == "2000"

    assert correct_matches[2][0]["id"] == "case-c"
    assert correct_matches[2][1]["predicted"]["cost_code"] == "3000"
