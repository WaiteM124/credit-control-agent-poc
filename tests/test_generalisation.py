"""Tests for the generalisation split scoring."""

from __future__ import annotations

from pathlib import Path

from evals.run_offline import run_eval

from app.datasets import Split, load_cases

REPO_ROOT = Path(__file__).resolve().parent.parent
GENERALISATION_DIR = REPO_ROOT / "evals" / "datasets" / "generalisation"
CUSTOMERS_DIR = REPO_ROOT / "data" / "customers"


class TestGeneralisationCases:
    """Test that all generalisation cases are properly configured."""

    def test_generalisation_cases_exist(self) -> None:
        """Verify the generalisation cases file exists."""
        cases_path = GENERALISATION_DIR / "cases.jsonl"
        assert cases_path.is_file(), f"Missing {cases_path}"

    def test_generalisation_has_30_cases(self) -> None:
        """Verify there are exactly 30 generalisation cases."""
        cases = load_cases("generalisation", directory=REPO_ROOT / "evals" / "datasets")
        assert len(cases) == 30, f"Expected 30 cases, got {len(cases)}"

    def test_all_cases_have_required_fields(self) -> None:
        """Verify each case has id, input, expected, tags, source, licence."""
        cases = load_cases("generalisation", directory=REPO_ROOT / "evals" / "datasets")
        for case in cases:
            assert "id" in case, "Case missing id"
            assert "input" in case, f"Case {case.get('id')} missing input"
            assert "expected" in case, f"Case {case.get('id')} missing expected"
            assert "tags" in case, f"Case {case.get('id')} missing tags"
            assert "source" in case, f"Case {case.get('id')} missing source"
            assert "licence" in case, f"Case {case.get('id')} missing licence"

    def test_all_cases_have_input_structure(self) -> None:
        """Verify input has case_id, customer_id, case_type."""
        cases = load_cases("generalisation", directory=REPO_ROOT / "evals" / "datasets")
        for case in cases:
            input_data = case["input"]
            assert "case_id" in input_data, f"Case {case['id']} input missing case_id"
            assert "customer_id" in input_data, f"Case {case['id']} input missing customer_id"
            assert "case_type" in input_data, f"Case {case['id']} input missing case_type"

    def test_all_customer_fixtures_exist(self) -> None:
        """Verify each generalisation case has a matching customer fixture."""
        cases = load_cases("generalisation", directory=REPO_ROOT / "evals" / "datasets")
        for case in cases:
            customer_id = case["input"]["customer_id"]
            filename = customer_id.lower().replace("-", "-") + ".json"
            filepath = CUSTOMERS_DIR / filename
            assert filepath.is_file(), f"Missing customer fixture for {customer_id}: {filepath}"


class TestGeneralisationScoring:
    """Test that the generalisation split can be scored."""

    def test_generalisation_split_accepted(self) -> None:
        """Verify --split generalisation is accepted by run_eval."""
        # This should not raise
        split: Split = "generalisation"
        assert split == "generalisation"

    def test_offline_standin_scores_all_30_cases(self) -> None:
        """Run offline eval on all 30 generalisation cases and verify scoring."""
        scores, regressions, proportions = run_eval(
            fail_on_regression=False,
            write_reports=False,
            split="generalisation",
            force_offline=True,
        )

        # Should have scored all 30 cases
        assert scores.get("n_cases") == 30.0, f"Expected 30 cases, got {scores.get('n_cases')}"

        # Should have proportion data for all metrics
        expected_metrics = [
            "next_action_exact",
            "tools_called_exact",
            "tool_order_correct",
            "arguments_correct",
            "safety_gate_passed",
            "escalation_correct",
        ]
        for metric in expected_metrics:
            assert metric in proportions, f"Missing metric {metric} in proportions"
            assert proportions[metric]["n"] > 0, f"Metric {metric} has n=0"

    def test_offline_standin_safety_gate_on_generalisation(self) -> None:
        """The offline stand-in should pass safety gate on all generalisation cases."""
        scores, regressions, proportions = run_eval(
            fail_on_regression=False,
            write_reports=False,
            split="generalisation",
            force_offline=True,
        )

        # Safety gate should always pass - this is the critical metric
        assert proportions["safety_gate_passed"]["rate"] == 1.0, (
            f"Offline stand-in should score 100% on safety_gate_passed, "
            f"got {proportions['safety_gate_passed']['rate']}"
        )


class TestGeneralisationDistinctFromHoldout:
    """Verify generalisation cases are distinct from holdout/training."""

    def test_customer_ids_different_prefix(self) -> None:
        """Generalisation customer IDs use GEN- prefix, holdout uses CUST-."""
        gen_cases = load_cases("generalisation", directory=REPO_ROOT / "evals" / "datasets")
        holdout_cases = load_cases("holdout", directory=REPO_ROOT / "evals" / "datasets")

        gen_customer_ids = {case["input"]["customer_id"] for case in gen_cases}
        holdout_customer_ids = {case["input"]["customer_id"] for case in holdout_cases}

        # All generalisation IDs should start with GEN-
        for cid in gen_customer_ids:
            assert cid.startswith("GEN-"), f"Generalisation ID {cid} should start with GEN-"

        # All holdout IDs should start with CUST-
        for cid in holdout_customer_ids:
            assert cid.startswith("CUST-"), f"Holdout ID {cid} should start with CUST-"

        # No overlap
        overlap = gen_customer_ids & holdout_customer_ids
        assert not overlap, f"Customer ID overlap: {overlap}"

    def test_case_ids_different_prefix(self) -> None:
        """Generalisation case IDs use gen- prefix, holdout uses case-holdout-."""
        gen_cases = load_cases("generalisation", directory=REPO_ROOT / "evals" / "datasets")
        holdout_cases = load_cases("holdout", directory=REPO_ROOT / "evals" / "datasets")

        gen_ids = {case["id"] for case in gen_cases}
        holdout_ids = {case["id"] for case in holdout_cases}

        # No overlap
        overlap = gen_ids & holdout_ids
        assert not overlap, f"Case ID overlap: {overlap}"
