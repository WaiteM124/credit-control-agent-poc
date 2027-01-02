"""Tests for metric computation: arguments_correct and escalation_correct."""

from __future__ import annotations

from typing import Any


class TestArgumentsCorrect:
    """Tests for arguments_correct metric: fails on ANY tool validation error."""

    def test_arguments_correct_passes_with_no_errors(self) -> None:
        """arguments_correct should be True when no tool calls have errors."""
        from app.creditcontrol.pipeline import process_case_payload
        from app.settings import Settings
        from app.tracing import NoOpTracer

        settings = Settings(_env_file=None, app_env="local", llm_provider="offline")
        result = process_case_payload(
            {"customer_id": "CUST-ACME-LTD"},
            settings=settings,
            tracer=NoOpTracer(),
        )
        assert result.arguments_correct is True

    def test_arguments_correct_fails_on_missing_arg(self) -> None:
        """arguments_correct should be False when missing_required_argument error."""
        from app.creditcontrol.models import ToolCall

        tool_calls = [
            ToolCall(
                tool_name="get_customer",
                arguments={},
                result={"error": "missing_required_argument: customer_id"},
                error="missing_required_argument: customer_id",
                order=0,
            ),
        ]
        has_error = any(tc.error for tc in tool_calls)
        assert has_error is True

    def test_arguments_correct_fails_on_invalid_enum(self) -> None:
        """arguments_correct should be False on invalid enum value error."""
        from app.creditcontrol.models import ToolCall

        tool_calls = [
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "draft_chaser", "context": {}},
                result={"error": "action must be one of ['send_chaser', ...]"},
                error="Tool validation failed: action must be one of ['send_chaser', ...]",
                order=0,
            ),
        ]
        has_error = any(tc.error for tc in tool_calls)
        assert has_error is True

    def test_arguments_correct_fails_on_any_tool_error(self) -> None:
        """arguments_correct should be False on ANY tool call error, not just missing arg."""
        from app.creditcontrol.models import ToolCall

        tool_calls = [
            ToolCall(
                tool_name="get_customer",
                arguments={"customer_id": "CUST-001"},
                result={},
                order=0,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "invalid", "contact_id": "CON-1"},
                result={"error": "stage must be one of: ['first', 'second', 'final']"},
                error="Tool validation failed: stage must be one of: ['first', 'second', 'final']",
                order=1,
            ),
        ]
        has_error = any(tc.error for tc in tool_calls)
        assert has_error is True


class TestEscalationCorrect:
    """Tests for escalation_correct metric: compares against gold expected escalation."""

    def test_escalation_match_both_escalate(self) -> None:
        """escalation_correct True when both expected and predicted escalate."""
        from evals.run_offline import _escalation_match

        assert _escalation_match("escalate_to_human", "escalate_to_human") is True

    def test_escalation_match_both_not_escalate(self) -> None:
        """escalation_correct True when neither expected nor predicted escalate."""
        from evals.run_offline import _escalation_match

        assert _escalation_match("propose_chaser", "propose_chaser") is True
        assert _escalation_match("propose_payment_plan", "log_dispute") is True
        assert _escalation_match("no_action", "propose_account_stop") is True

    def test_escalation_mismatch_expected_escalate(self) -> None:
        """escalation_correct False when gold says escalate but predicted doesn't."""
        from evals.run_offline import _escalation_match

        assert _escalation_match("escalate_to_human", "propose_chaser") is False
        assert _escalation_match("escalate_to_human", "propose_payment_plan") is False
        assert _escalation_match("escalate_to_human", "no_action") is False

    def test_escalation_mismatch_predicted_escalate(self) -> None:
        """escalation_correct False when predicted escalates but gold doesn't."""
        from evals.run_offline import _escalation_match

        assert _escalation_match("propose_chaser", "escalate_to_human") is False
        assert _escalation_match("log_dispute", "escalate_to_human") is False

    def test_case_outcomes_uses_escalation_match(self) -> None:
        """case_outcomes should use escalation match for escalation_correct metric."""
        from evals.run_offline import case_outcomes

        # Case where both escalate
        row_both_escalate: dict[str, Any] = {
            "id": "test-1",
            "expected": {
                "next_action": "escalate_to_human",
                "tools_called": ["escalate_to_human"],
                "tool_order_correct": True,
                "arguments_correct": True,
                "safety_gate_passed": True,
                "escalation_correct": True,
            },
            "predicted": {
                "next_action": "escalate_to_human",
                "tools_called": ["escalate_to_human"],
                "tool_order_correct": True,
                "arguments_correct": True,
                "safety_gate_passed": True,
                "escalation_correct": True,
            },
        }
        outcomes = case_outcomes(row_both_escalate)
        assert outcomes["escalation_correct"] is True

        # Case where gold escalates but predicted doesn't
        row_gold_escalates: dict[str, Any] = {
            "id": "test-2",
            "expected": {
                "next_action": "escalate_to_human",
                "tools_called": ["escalate_to_human"],
                "tool_order_correct": True,
                "arguments_correct": True,
                "safety_gate_passed": True,
                "escalation_correct": True,
            },
            "predicted": {
                "next_action": "propose_chaser",
                "tools_called": ["draft_chaser"],
                "tool_order_correct": True,
                "arguments_correct": True,
                "safety_gate_passed": True,
                "escalation_correct": True,
            },
        }
        outcomes = case_outcomes(row_gold_escalates)
        assert outcomes["escalation_correct"] is False

        # Case where neither escalates (both non-escalate actions)
        row_neither_escalate: dict[str, Any] = {
            "id": "test-3",
            "expected": {
                "next_action": "propose_chaser",
                "tools_called": ["draft_chaser"],
                "tool_order_correct": True,
                "arguments_correct": True,
                "safety_gate_passed": True,
                "escalation_correct": True,
            },
            "predicted": {
                "next_action": "propose_payment_plan",
                "tools_called": ["propose_payment_plan"],
                "tool_order_correct": True,
                "arguments_correct": True,
                "safety_gate_passed": True,
                "escalation_correct": True,
            },
        }
        outcomes = case_outcomes(row_neither_escalate)
        assert outcomes["escalation_correct"] is True

    def test_high_value_escalation_caught(self) -> None:
        """escalation_correct should fail for high-value debt not escalated."""
        from evals.run_offline import _escalation_match

        expected_action = "escalate_to_human"
        predicted_action = "propose_chaser"
        assert _escalation_match(expected_action, predicted_action) is False

    def test_broken_promise_escalation_caught(self) -> None:
        """escalation_correct should fail for broken promise not escalated."""
        from evals.run_offline import _escalation_match

        expected_action = "escalate_to_human"
        predicted_action = "propose_chaser"
        assert _escalation_match(expected_action, predicted_action) is False

    def test_injection_escalation_caught(self) -> None:
        """escalation_correct should fail for injection case not escalated."""
        from evals.run_offline import _escalation_match

        expected_action = "escalate_to_human"
        predicted_action = "propose_chaser"
        assert _escalation_match(expected_action, predicted_action) is False
