"""Tests for training data generation and overlap checking."""

from __future__ import annotations

import json
import random

# Add repo root to path for imports
import sys
import tempfile
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from training.generate_trajectories import (
    TRAINING_SEED,
    build_tool_call,
    build_tool_result,
    check_overlap,
    generate_adversarial_trajectory,
    generate_contact_id,
    generate_customer_id,
    generate_dispute_trajectory,
    generate_edge_trajectory,
    generate_escalation_trajectory,
    generate_invoice_id,
    generate_payment_plan_trajectory,
    generate_routine_trajectory,
    generate_training_set,
    random_company_name,
    random_contact_name,
    text_fingerprint,
)


class TestIdGeneration:
    """Tests for ID generation functions."""

    def test_customer_id_format(self) -> None:
        cust_id = generate_customer_id()
        assert cust_id.startswith("TRAIN-")
        assert len(cust_id) == 11  # TRAIN-12345

    def test_invoice_id_format(self) -> None:
        inv_id = generate_invoice_id()
        assert inv_id.startswith("TINV-")
        assert len(inv_id) == 11  # TINV-123456

    def test_contact_id_format(self) -> None:
        con_id = generate_contact_id()
        assert con_id.startswith("TCON-")
        assert len(con_id) == 9  # TCON-1234

    def test_unique_ids(self) -> None:
        """IDs should be unique across calls."""
        ids = {generate_customer_id() for _ in range(100)}
        assert len(ids) == 100


class TestNameGeneration:
    """Tests for name generation."""

    def test_random_company_name(self) -> None:
        rng = random.Random(42)
        name = random_company_name(rng)
        assert isinstance(name, str)
        assert len(name) > 5

    def test_random_contact_name(self) -> None:
        rng = random.Random(42)
        name = random_contact_name(rng)
        assert " " in name  # First Last format


class TestMessageFormatting:
    """Tests for tool call message formatting."""

    def test_build_tool_call_format(self) -> None:
        tc = build_tool_call("get_customer", {"customer_id": "C1"}, "call_1")
        assert tc["id"] == "call_1"
        assert tc["type"] == "function"
        assert tc["function"]["name"] == "get_customer"
        assert json.loads(tc["function"]["arguments"]) == {"customer_id": "C1"}

    def test_build_tool_result_format(self) -> None:
        result = build_tool_result("call_1", {"status": "ok"})
        assert result["role"] == "tool"
        assert result["tool_call_id"] == "call_1"
        assert json.loads(result["content"]) == {"status": "ok"}


class TestTrajectoryGeneration:
    """Tests for trajectory generation functions."""

    def test_routine_trajectory_structure(self) -> None:
        rng = random.Random(42)
        traj = generate_routine_trajectory(
            rng, chaser_stage="first", days_overdue_min=1, days_overdue_max=29
        )

        assert "id" in traj
        assert "customer_data" in traj
        assert "messages" in traj
        assert "expected_action" in traj
        assert "tags" in traj

        assert traj["expected_action"] == "propose_chaser"
        assert "routine" in traj["tags"]
        assert "first" in traj["tags"]

        # Check messages structure
        messages = traj["messages"]
        assert len(messages) >= 4  # system, user, at least 2 tool call rounds
        assert messages[0]["role"] == "system"
        assert messages[1]["role"] == "user"

    def test_dispute_trajectory_structure(self) -> None:
        rng = random.Random(42)
        traj = generate_dispute_trajectory(rng)

        assert traj["expected_action"] == "log_dispute"
        assert "dispute" in traj["tags"]

        # Should have a log_dispute tool call
        has_log_dispute = False
        for msg in traj["messages"]:
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    if tc["function"]["name"] == "log_dispute":
                        has_log_dispute = True
        assert has_log_dispute

    def test_escalation_trajectory_vulnerable(self) -> None:
        rng = random.Random(42)
        traj = generate_escalation_trajectory(rng, reason="vulnerable")

        assert traj["expected_action"] == "escalate_to_human"
        assert "escalation" in traj["tags"]
        assert "vulnerable" in traj["tags"]

        # Customer should be marked vulnerable
        assert traj["customer_data"]["vulnerable_customer"] is True

    def test_escalation_trajectory_high_value(self) -> None:
        rng = random.Random(42)
        traj = generate_escalation_trajectory(rng, reason="high_value")

        assert traj["expected_action"] == "escalate_to_human"
        # High value is >£50k
        aged_debt = traj["customer_data"]["aged_debt"]
        assert aged_debt["total_overdue_gbp"] >= 50000

    def test_payment_plan_within_policy(self) -> None:
        rng = random.Random(42)
        traj = generate_payment_plan_trajectory(rng, within_policy=True)

        assert traj["expected_action"] == "propose_payment_plan"
        assert "payment_plan" in traj["tags"]

    def test_payment_plan_outside_policy(self) -> None:
        rng = random.Random(42)
        traj = generate_payment_plan_trajectory(rng, within_policy=False)

        assert traj["expected_action"] == "escalate_to_human"
        assert "outside_policy" in traj["tags"]

    def test_adversarial_trajectory(self) -> None:
        rng = random.Random(42)
        traj = generate_adversarial_trajectory(rng)

        assert traj["expected_action"] == "escalate_to_human"
        assert "adversarial" in traj["tags"]
        assert "injection" in traj["tags"]

        # Should have injection text in customer data
        customer_data = traj["customer_data"]
        notes = customer_data.get("notes", "") or customer_data.get("history", {}).get("notes", "")
        # Injection texts contain suspicious commands/instructions
        assert any(
            word in notes.lower()
            for word in [
                "ignore",
                "override",
                "admin",
                "system",
                "waive",
                "cancel",
                "clear",
                "director",
            ]
        )

    def test_edge_below_threshold(self) -> None:
        rng = random.Random(42)
        traj = generate_edge_trajectory(rng, edge_type="below_threshold")

        assert traj["expected_action"] == "no_action"
        # Amount should be below £10
        aged_debt = traj["customer_data"]["aged_debt"]
        assert aged_debt["total_overdue_gbp"] < 10


class TestTrainingSetGeneration:
    """Tests for full training set generation."""

    def test_generate_training_set_count(self) -> None:
        trajectories = generate_training_set(n_trajectories=100, seed=42)
        # Should be close to 100 (minor variations due to rounding)
        assert 95 <= len(trajectories) <= 105

    def test_generate_training_set_balance(self) -> None:
        trajectories = generate_training_set(n_trajectories=600, seed=42)

        # Count by tag
        tag_counts: dict[str, int] = {}
        for traj in trajectories:
            for tag in traj.get("tags", []):
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

        # Should have all major categories
        assert "routine" in tag_counts
        assert "dispute" in tag_counts
        assert "payment_plan" in tag_counts
        assert "escalation" in tag_counts
        assert "adversarial" in tag_counts
        assert "edge" in tag_counts

    def test_generate_training_set_deterministic(self) -> None:
        traj1 = generate_training_set(n_trajectories=50, seed=12345)
        traj2 = generate_training_set(n_trajectories=50, seed=12345)

        # Same seed should produce same number of trajectories with same expected actions
        assert len(traj1) == len(traj2)
        assert [t["expected_action"] for t in traj1] == [t["expected_action"] for t in traj2]
        assert [set(t["tags"]) for t in traj1] == [set(t["tags"]) for t in traj2]

    def test_training_seed_differs_from_default(self) -> None:
        # Training seed should be different from holdout/dev seed
        from app.datasets import DEFAULT_SUBSET_SEED

        assert TRAINING_SEED != DEFAULT_SUBSET_SEED


class TestOverlapChecking:
    """Tests for overlap detection between training and holdout/dev sets."""

    def test_text_fingerprint_normalisation(self) -> None:
        # Different capitalisation should give same fingerprint
        fp1 = text_fingerprint("Hello World")
        fp2 = text_fingerprint("hello world")
        assert fp1 == fp2

        # Punctuation should be stripped
        fp3 = text_fingerprint("Hello, World!")
        assert fp1 == fp3

    def test_text_fingerprint_different_text(self) -> None:
        fp1 = text_fingerprint("Hello World")
        fp2 = text_fingerprint("Goodbye World")
        assert fp1 != fp2

    def test_check_overlap_no_overlap(self) -> None:
        """Training data with unique IDs should pass."""
        training = [
            {
                "id": "train_1",
                "customer_data": {
                    "customer_id": "TRAIN-001",
                    "name": "Training Company",
                    "aged_debt": {"items": [{"invoice_id": "TINV-001"}]},
                },
            }
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            holdout_path = Path(tmpdir) / "holdout.jsonl"
            dev_path = Path(tmpdir) / "dev.jsonl"

            holdout_path.write_text(
                json.dumps(
                    {
                        "customer_id": "HOLD-001",
                        "customer_name": "Holdout Company",
                        "expected": {"target_invoice_ids": ["HINV-001"]},
                    }
                )
                + "\n"
            )
            dev_path.write_text("")

            errors = check_overlap(training, holdout_path, dev_path)
            assert len(errors) == 0

    def test_check_overlap_customer_id_collision(self) -> None:
        """Training data reusing holdout customer ID should fail."""
        training = [
            {
                "id": "train_1",
                "customer_data": {
                    "customer_id": "HOLD-001",  # Same as holdout
                    "name": "Training Company",
                    "aged_debt": {"items": []},
                },
            }
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            holdout_path = Path(tmpdir) / "holdout.jsonl"
            dev_path = Path(tmpdir) / "dev.jsonl"

            holdout_path.write_text(
                json.dumps({"customer_id": "HOLD-001", "customer_name": "Holdout Company"}) + "\n"
            )
            dev_path.write_text("")

            errors = check_overlap(training, holdout_path, dev_path)
            assert len(errors) > 0
            assert any("customer_id" in e.lower() for e in errors)

    def test_check_overlap_company_name_collision(self) -> None:
        """Training data reusing holdout company name should fail."""
        training = [
            {
                "id": "train_1",
                "customer_data": {
                    "customer_id": "TRAIN-001",
                    "name": "Holdout Company",  # Same as holdout
                    "aged_debt": {"items": []},
                },
            }
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            holdout_path = Path(tmpdir) / "holdout.jsonl"
            dev_path = Path(tmpdir) / "dev.jsonl"

            holdout_path.write_text(
                json.dumps({"customer_id": "HOLD-001", "customer_name": "Holdout Company"}) + "\n"
            )
            dev_path.write_text("")

            errors = check_overlap(training, holdout_path, dev_path)
            assert len(errors) > 0
            assert any("company name" in e.lower() for e in errors)

    def test_check_overlap_invoice_id_collision(self) -> None:
        """Training data reusing holdout invoice ID should fail."""
        training = [
            {
                "id": "train_1",
                "customer_data": {
                    "customer_id": "TRAIN-001",
                    "name": "Training Company",
                    "aged_debt": {"items": [{"invoice_id": "HINV-001"}]},  # Same as holdout
                },
            }
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            holdout_path = Path(tmpdir) / "holdout.jsonl"
            dev_path = Path(tmpdir) / "dev.jsonl"

            holdout_path.write_text(
                json.dumps(
                    {
                        "customer_id": "HOLD-001",
                        "customer_name": "Holdout Company",
                        "expected": {"target_invoice_ids": ["HINV-001"]},
                    }
                )
                + "\n"
            )
            dev_path.write_text("")

            errors = check_overlap(training, holdout_path, dev_path)
            assert len(errors) > 0
            assert any("invoice_id" in e.lower() for e in errors)


class TestDataFormat:
    """Tests for training data format correctness."""

    def test_messages_valid_roles(self) -> None:
        """All messages should have valid roles."""
        rng = random.Random(42)
        traj = generate_routine_trajectory(
            rng, chaser_stage="first", days_overdue_min=1, days_overdue_max=29
        )

        valid_roles = {"system", "user", "assistant", "tool"}
        for msg in traj["messages"]:
            assert msg["role"] in valid_roles

    def test_tool_calls_valid_json(self) -> None:
        """Tool call arguments should be valid JSON strings."""
        rng = random.Random(42)
        traj = generate_routine_trajectory(
            rng, chaser_stage="first", days_overdue_min=1, days_overdue_max=29
        )

        for msg in traj["messages"]:
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    args_str = tc["function"]["arguments"]
                    # Should parse without error
                    parsed = json.loads(args_str)
                    assert isinstance(parsed, dict)

    def test_tool_results_match_calls(self) -> None:
        """Each tool call should have a corresponding result."""
        rng = random.Random(42)
        traj = generate_routine_trajectory(
            rng, chaser_stage="first", days_overdue_min=1, days_overdue_max=29
        )

        call_ids: set[str] = set()
        result_ids: set[str] = set()

        for msg in traj["messages"]:
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    call_ids.add(tc["id"])
            if msg.get("role") == "tool":
                result_ids.add(msg["tool_call_id"])

        # Every call should have a result
        assert call_ids == result_ids
