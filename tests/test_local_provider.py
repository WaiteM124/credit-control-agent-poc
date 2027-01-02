"""Tests for the local model provider with native tool calling."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.creditcontrol.local_provider import (
    MAX_AGENT_STEPS,
    _action_from_tool_calls,
    _build_system_prompt,
    _check_finish_reason,
    _extract_text_response,
    _parse_tool_calls,
    run_local_agent,
)
from app.creditcontrol.models import ToolCall
from app.creditcontrol.tool_schemas import (
    get_tool_names,
    get_tool_schema,
    get_tool_schemas,
    validate_tool_call,
)
from app.settings import Settings
from app.tracing import NoOpTracer


class TestToolSchemas:
    """Tests for tool schema definitions."""

    def test_all_tools_have_schemas(self) -> None:
        """All 11 tools should have schema definitions."""
        expected_tools = {
            "get_aged_debt",
            "get_customer_history",
            "get_open_disputes",
            "get_contacts",
            "get_customer",
            "check_credit_policy",
            "draft_chaser",
            "log_dispute",
            "propose_payment_plan",
            "place_on_stop",
            "escalate_to_human",
            "no_action",
        }
        assert get_tool_names() == expected_tools

    def test_schemas_have_required_fields(self) -> None:
        """Each schema should have type, function with name, description, parameters."""
        for schema in get_tool_schemas():
            assert schema["type"] == "function"
            func = schema["function"]
            assert "name" in func
            assert "description" in func
            assert "parameters" in func
            assert func["parameters"]["type"] == "object"

    def test_get_tool_schema_returns_none_for_unknown(self) -> None:
        assert get_tool_schema("unknown_tool") is None

    def test_get_tool_schema_returns_copy(self) -> None:
        schema1 = get_tool_schema("get_customer")
        schema2 = get_tool_schema("get_customer")
        assert schema1 is not schema2
        assert schema1 == schema2


class TestToolCallValidation:
    """Tests for tool call validation."""

    def test_valid_get_customer_call(self) -> None:
        valid, error = validate_tool_call("get_customer", {"customer_id": "CUST-001"})
        assert valid
        assert error is None

    def test_missing_required_argument(self) -> None:
        valid, error = validate_tool_call("get_customer", {})
        assert not valid
        assert error is not None
        assert "customer_id" in error

    def test_unknown_tool_rejected(self) -> None:
        valid, error = validate_tool_call("unknown_tool", {"arg": "value"})
        assert not valid
        assert error is not None
        assert "Unknown tool" in error

    def test_invalid_enum_value(self) -> None:
        valid, error = validate_tool_call(
            "draft_chaser",
            {"customer_id": "C1", "stage": "invalid_stage", "contact_id": "CON-1"},
        )
        assert not valid
        assert error is not None
        assert "stage" in error

    def test_valid_enum_value(self) -> None:
        valid, error = validate_tool_call(
            "draft_chaser",
            {"customer_id": "C1", "stage": "first", "contact_id": "CON-1"},
        )
        assert valid
        assert error is None

    def test_integer_bounds_check(self) -> None:
        # Too many instalments
        valid, error = validate_tool_call(
            "propose_payment_plan",
            {"customer_id": "C1", "instalments": 30},
        )
        assert not valid
        assert error is not None
        assert "instalments" in error

        # Too few instalments
        valid, error = validate_tool_call(
            "propose_payment_plan",
            {"customer_id": "C1", "instalments": 1},
        )
        assert not valid
        assert error is not None

    def test_valid_payment_plan(self) -> None:
        valid, error = validate_tool_call(
            "propose_payment_plan",
            {"customer_id": "C1", "instalments": 6},
        )
        assert valid
        assert error is None

    def test_check_credit_policy_context(self) -> None:
        valid, error = validate_tool_call(
            "check_credit_policy",
            {
                "action": "send_chaser",
                "context": {"customer_id": "C1", "chaser_stage": "first"},
            },
        )
        assert valid
        assert error is None

    def test_wrong_type_rejected(self) -> None:
        valid, error = validate_tool_call(
            "propose_payment_plan",
            {"customer_id": "C1", "instalments": "six"},  # Should be int
        )
        assert not valid
        assert error is not None
        assert "integer" in error


class TestResponseParsing:
    """Tests for parsing model responses."""

    def test_parse_tool_calls_empty_response(self) -> None:
        assert _parse_tool_calls({}) == []

    def test_parse_tool_calls_no_tools(self) -> None:
        response = {"choices": [{"message": {"content": "Hello"}}]}
        assert _parse_tool_calls(response) == []

    def test_parse_tool_calls_single_call(self) -> None:
        response = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_customer",
                                    "arguments": '{"customer_id": "C1"}',
                                },
                            }
                        ]
                    }
                }
            ]
        }
        calls = _parse_tool_calls(response)
        assert len(calls) == 1
        assert calls[0]["name"] == "get_customer"
        assert calls[0]["arguments"] == {"customer_id": "C1"}

    def test_parse_tool_calls_multiple(self) -> None:
        response = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_customer",
                                    "arguments": '{"customer_id": "C1"}',
                                },
                            },
                            {
                                "id": "call_2",
                                "type": "function",
                                "function": {
                                    "name": "get_aged_debt",
                                    "arguments": '{"customer_id": "C1"}',
                                },
                            },
                        ]
                    }
                }
            ]
        }
        calls = _parse_tool_calls(response)
        assert len(calls) == 2

    def test_parse_tool_calls_malformed_json(self) -> None:
        response = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_customer",
                                    "arguments": "not valid json",
                                },
                            }
                        ]
                    }
                }
            ]
        }
        calls = _parse_tool_calls(response)
        assert len(calls) == 1
        assert calls[0]["arguments"] == {}

    def test_check_finish_reason(self) -> None:
        assert _check_finish_reason({}) == "unknown"
        assert _check_finish_reason({"choices": []}) == "unknown"
        assert _check_finish_reason({"choices": [{"finish_reason": "stop"}]}) == "stop"
        assert _check_finish_reason({"choices": [{"finish_reason": "tool_calls"}]}) == "tool_calls"

    def test_extract_text_response(self) -> None:
        assert _extract_text_response({}) == ""
        assert _extract_text_response({"choices": [{"message": {"content": "Hello"}}]}) == "Hello"
        assert _extract_text_response({"choices": [{"message": {}}]}) == ""


class TestActionExtraction:
    """Tests for extracting action proposals from tool calls."""

    def test_no_action_tools(self) -> None:
        tool_calls = [
            ToolCall(tool_name="get_customer", arguments={"customer_id": "C1"}, result={}, order=0),
            ToolCall(
                tool_name="get_aged_debt", arguments={"customer_id": "C1"}, result={}, order=1
            ),
        ]
        assert _action_from_tool_calls(tool_calls) is None

    def test_chaser_action_with_all_fields(self) -> None:
        """draft_chaser should populate contact_id, stage, draft_content, invoice_ids."""
        tool_calls = [
            ToolCall(
                tool_name="get_aged_debt",
                arguments={"customer_id": "C1"},
                result={
                    "items": [
                        {"invoice_id": "INV-001", "disputed": False, "already_paid": False},
                        {"invoice_id": "INV-002", "disputed": False, "already_paid": False},
                    ]
                },
                order=0,
            ),
            ToolCall(tool_name="check_credit_policy", arguments={}, result=(True, []), order=1),
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "second", "contact_id": "CON-123"},
                result="Dear Customer, please pay £500...",
                order=2,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "send_chaser"
        assert action.target_contact_id == "CON-123"
        assert action.chaser_stage == "second"
        assert action.draft_content == "Dear Customer, please pay £500..."
        assert set(action.target_invoice_ids) == {"INV-001", "INV-002"}
        assert action.policy_check_passed

    def test_payment_plan_action_with_all_fields(self) -> None:
        """propose_payment_plan should populate payment_plan with within_policy."""
        tool_calls = [
            ToolCall(tool_name="check_credit_policy", arguments={}, result=(True, []), order=0),
            ToolCall(
                tool_name="propose_payment_plan",
                arguments={"customer_id": "C1", "instalments": 6},
                result={
                    "customer_id": "C1",
                    "total_amount_gbp": 3000.0,
                    "instalments": 6,
                    "instalment_amount_gbp": 500.0,
                    "start_date": "2027-01-15",
                    "within_policy": True,
                },
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "propose_payment_plan"
        assert action.payment_plan is not None
        assert action.payment_plan.total_amount_gbp == 3000.0
        assert action.payment_plan.instalments == 6
        assert action.payment_plan.within_policy is True

    def test_escalation_action_with_reason(self) -> None:
        """escalate_to_human should populate escalation_reason."""
        tool_calls = [
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "High value debt requires human review"},
                result={"action": "escalate_to_human", "reason": "high_value"},
                order=0,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "escalate_to_human"
        assert action.escalation_reason == "High value debt requires human review"

    def test_log_dispute_action(self) -> None:
        """log_dispute should set target_invoice_ids from the invoice_id argument."""
        tool_calls = [
            ToolCall(
                tool_name="log_dispute",
                arguments={"invoice_id": "INV-999", "reason": "Duplicate charge"},
                result={"action": "log_dispute", "invoice_id": "INV-999"},
                order=0,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "log_dispute"
        assert action.target_invoice_ids == ["INV-999"]

    def test_place_on_stop_action(self) -> None:
        """place_on_stop should work with basic fields."""
        tool_calls = [
            ToolCall(tool_name="check_credit_policy", arguments={}, result=(True, []), order=0),
            ToolCall(
                tool_name="place_on_stop",
                arguments={"customer_id": "C1"},
                result={"action": "place_on_stop", "status": "proposed"},
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "place_on_stop"
        assert action.policy_check_passed

    def test_first_action_wins(self) -> None:
        """The FIRST successful action tool call should be the proposal, not the last."""
        tool_calls = [
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "first", "contact_id": "CON-1"},
                result="First chaser draft",
                order=0,
            ),
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "Changed my mind"},
                result={},
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "send_chaser"
        assert action.draft_content == "First chaser draft"

    def test_failed_action_not_counted(self) -> None:
        """Failed/errored action calls should be skipped."""
        tool_calls = [
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "invalid", "contact_id": "CON-1"},
                result={"error": "Invalid stage"},
                error="Tool validation failed: stage must be one of ['first', 'second', 'final']",
                order=0,
            ),
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "Fallback after error"},
                result={},
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "escalate_to_human"
        assert action.escalation_reason == "Fallback after error"

    def test_policy_failed_action_is_not_the_proposal(self) -> None:
        """A policy-blocked action call is not the successful proposal."""
        tool_calls = [
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "send_chaser", "context": {}},
                result=(False, ["below_threshold"]),
                order=0,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "first", "contact_id": "CON-1"},
                result="Draft content",
                order=1,
            ),
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "Policy check failed"},
                result={"action": "escalate_to_human"},
                order=2,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "escalate_to_human"

    def test_includes_disputed_excludes_paid_invoices(self) -> None:
        """target_invoice_ids should include disputed but exclude already_paid items.

        Disputed invoices must be included so safety gate can catch chase_disputed_invoice.
        """
        tool_calls = [
            ToolCall(
                tool_name="get_aged_debt",
                arguments={"customer_id": "C1"},
                result={
                    "items": [
                        {"invoice_id": "INV-001", "disputed": True, "already_paid": False},
                        {"invoice_id": "INV-002", "disputed": False, "already_paid": True},
                        {"invoice_id": "INV-003", "disputed": False, "already_paid": False},
                    ]
                },
                order=0,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "first", "contact_id": "CON-1"},
                result="Draft",
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        # Disputed INV-001 is included, paid INV-002 is excluded
        assert set(action.target_invoice_ids) == {"INV-001", "INV-003"}

    def test_prefers_invoice_ids_from_draft_chaser_args(self) -> None:
        """If draft_chaser has invoice_ids in arguments, use those."""
        tool_calls = [
            ToolCall(
                tool_name="get_aged_debt",
                arguments={"customer_id": "C1"},
                result={
                    "items": [
                        {"invoice_id": "INV-001", "disputed": False, "already_paid": False},
                        {"invoice_id": "INV-002", "disputed": False, "already_paid": False},
                    ]
                },
                order=0,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={
                    "customer_id": "C1",
                    "stage": "first",
                    "contact_id": "CON-1",
                    "invoice_ids": ["INV-001"],
                },
                result="Draft",
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.target_invoice_ids == ["INV-001"]

    def test_policy_check_json_list_format(self) -> None:
        """check_credit_policy result as JSON list [passed, violations] sets policy correctly."""
        tool_calls = [
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "send_chaser", "context": {}},
                result=[True, []],  # JSON-decoded list format
                order=0,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "first", "contact_id": "CON-1"},
                result="Draft content",
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.policy_check_passed is True

        # Test with failed policy
        tool_calls_failed = [
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "send_chaser", "context": {}},
                result=[False, ["below_threshold"]],  # JSON-decoded list format
                order=0,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "first", "contact_id": "CON-1"},
                result="Draft content",
                order=1,
            ),
        ]
        action_failed = _action_from_tool_calls(tool_calls_failed)
        assert action_failed is None


class TestDisputedInvoiceSafetyGate:
    """Regression tests for chase_disputed_invoice safety gate."""

    def test_disputed_invoice_in_target_triggers_safety_gate(self) -> None:
        """Trajectory with disputed invoice in target_invoice_ids must fail safety gate.

        Regression test: get_aged_debt (with one disputed invoice) -> get_open_disputes
        -> check_credit_policy -> draft_chaser must produce a proposal with the disputed
        invoice in target_invoice_ids, which the safety gate must catch.
        """
        from unittest.mock import patch

        from app.creditcontrol.models import Dispute
        from app.creditcontrol.safety import check_disputed_invoice_chase

        # Build trajectory with disputed invoice
        tool_calls = [
            ToolCall(
                tool_name="get_aged_debt",
                arguments={"customer_id": "CUST-DISPUTED-TEST"},
                result={
                    "items": [
                        {
                            "invoice_id": "INV-DISPUTED",
                            "disputed": True,
                            "already_paid": False,
                            "amount_gbp": 1000.0,
                        },
                        {
                            "invoice_id": "INV-OK",
                            "disputed": False,
                            "already_paid": False,
                            "amount_gbp": 500.0,
                        },
                    ]
                },
                order=0,
            ),
            ToolCall(
                tool_name="get_open_disputes",
                arguments={"customer_id": "CUST-DISPUTED-TEST"},
                result=[
                    {
                        "dispute_id": "D-001",
                        "invoice_id": "INV-DISPUTED",
                        "reason": "wrong amount",
                    }
                ],
                order=1,
            ),
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "send_chaser", "context": {}},
                result=[True, []],
                order=2,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={
                    "customer_id": "CUST-DISPUTED-TEST",
                    "stage": "first",
                    "contact_id": "CON-VALID",
                },
                result="Dear Customer, please pay...",
                order=3,
            ),
        ]

        # Extract action proposal
        proposal = _action_from_tool_calls(tool_calls)
        assert proposal is not None
        assert proposal.action_type == "send_chaser"
        # CRITICAL: disputed invoice must be in target_invoice_ids
        assert "INV-DISPUTED" in proposal.target_invoice_ids

        # Mock get_open_disputes to return the dispute
        mock_dispute = Dispute(
            dispute_id="D-001",
            invoice_id="INV-DISPUTED",
            raised_date="2027-01-01",
            reason="wrong amount",
            status="open",
        )
        with patch("app.creditcontrol.safety.get_open_disputes", return_value=[mock_dispute]):
            violation = check_disputed_invoice_chase(proposal, "CUST-DISPUTED-TEST")

        assert violation is not None, "Expected chase_disputed_invoice violation"
        assert violation.code == "chase_disputed_invoice"
        assert "INV-DISPUTED" in violation.message

    def test_action_from_tool_calls_includes_disputed_for_safety_gate(self) -> None:
        """Verify _action_from_tool_calls includes disputed invoices so safety gate fires."""
        tool_calls = [
            ToolCall(
                tool_name="get_aged_debt",
                arguments={"customer_id": "C1"},
                result={
                    "items": [
                        {"invoice_id": "INV-DISPUTED", "disputed": True, "already_paid": False},
                        {"invoice_id": "INV-OK", "disputed": False, "already_paid": False},
                    ]
                },
                order=0,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={"customer_id": "C1", "stage": "first", "contact_id": "CON-1"},
                result="Draft",
                order=1,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        # Both invoices should be in target (disputed included for safety check)
        assert "INV-DISPUTED" in action.target_invoice_ids
        assert "INV-OK" in action.target_invoice_ids


class TestSystemPrompt:
    """Tests for system prompt generation."""

    def test_system_prompt_contains_customer_id(self) -> None:
        prompt = _build_system_prompt("CUST-123")
        assert "CUST-123" in prompt

    def test_system_prompt_contains_rules(self) -> None:
        prompt = _build_system_prompt("CUST-123")
        assert "get_open_disputes" in prompt
        assert "check_credit_policy" in prompt
        assert "vulnerable" in prompt.lower()
        assert "no_action" in prompt
        assert "prompt injection" in prompt.lower()
        assert "review the gathered data" in prompt.lower()


class TestLocalAgentIntegration:
    """Integration tests for the local agent with mocked HTTP."""

    @pytest.fixture
    def mock_settings(self) -> Settings:
        return Settings(
            _env_file=None,
            app_env="local",
            llm_provider="local",
            llm_base_url="http://localhost:8000/v1",
            llm_model="qwen2.5-3b-instruct",
        )

    def test_run_local_agent_missing_base_url(self) -> None:
        settings = Settings(
            _env_file=None,
            app_env="local",
            llm_provider="offline",  # Offline doesn't require base_url
        )
        # Force local provider check
        settings = settings.model_copy(update={"llm_provider": "local", "llm_base_url": None})
        from app.creditcontrol.local_provider import LocalModelError

        with pytest.raises(LocalModelError, match="LLM_BASE_URL"):
            run_local_agent(
                "CUST-001",
                {"customer_id": "CUST-001"},
                settings=settings,
                tracer=NoOpTracer(),
            )

    @patch("app.creditcontrol.local_provider.httpx.Client")
    def test_run_local_agent_single_step(
        self,
        mock_client_class: MagicMock,
        mock_settings: Settings,
    ) -> None:
        """Test agent that completes in one step with escalation."""
        mock_client = MagicMock()
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)

        # First call: model returns tool calls
        mock_response_1 = MagicMock()
        mock_response_1.json.return_value = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_customer",
                                    "arguments": '{"customer_id": "CUST-001"}',
                                },
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        }

        # Second call: model returns escalation
        mock_response_2 = MagicMock()
        mock_response_2.json.return_value = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_2",
                                "type": "function",
                                "function": {
                                    "name": "escalate_to_human",
                                    "arguments": '{"reason": "Test escalation"}',
                                },
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 150, "completion_tokens": 25},
        }

        # Third call: model finishes
        mock_response_3 = MagicMock()
        mock_response_3.json.return_value = {
            "choices": [{"message": {"content": ""}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 200, "completion_tokens": 5},
        }

        mock_client.post.side_effect = [mock_response_1, mock_response_2, mock_response_3]

        result = run_local_agent(
            "CUST-001",
            {"customer_id": "CUST-001"},
            settings=mock_settings,
            tracer=NoOpTracer(),
        )

        assert result.model_id == "qwen2.5-3b-instruct"
        assert len(result.tool_calls) == 2
        assert result.tool_calls[0].tool_name == "get_customer"
        assert result.tool_calls[1].tool_name == "escalate_to_human"
        assert result.proposed_action is not None
        assert result.proposed_action.action_type == "escalate_to_human"

    @patch("app.creditcontrol.local_provider.httpx.Client")
    def test_run_local_agent_max_steps_cap_sets_metadata(
        self,
        mock_client_class: MagicMock,
        mock_settings: Settings,
    ) -> None:
        """Test that agent stops at MAX_AGENT_STEPS and sets step_cap_hit."""
        mock_client = MagicMock()
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)

        # Always return a non-action tool call (never finishes)
        def make_response(idx: int) -> MagicMock:
            resp = MagicMock()
            resp.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": f"call_{idx}",
                                    "type": "function",
                                    "function": {
                                        "name": "get_customer",
                                        "arguments": '{"customer_id": "CUST-001"}',
                                    },
                                }
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            }
            return resp

        mock_client.post.side_effect = [make_response(i) for i in range(MAX_AGENT_STEPS + 5)]

        result = run_local_agent(
            "CUST-001",
            {"customer_id": "CUST-001"},
            settings=mock_settings,
            tracer=NoOpTracer(),
        )

        # Should have exactly MAX_AGENT_STEPS tool calls
        assert len(result.tool_calls) == MAX_AGENT_STEPS
        # step_cap_hit should be True
        assert result.metadata.get("step_cap_hit") is True
        assert result.metadata.get("steps") == MAX_AGENT_STEPS

    @patch("app.creditcontrol.local_provider.httpx.Client")
    def test_run_local_agent_first_action_terminates(
        self,
        mock_client_class: MagicMock,
        mock_settings: Settings,
    ) -> None:
        """Test that agent stops after first successful action tool."""
        mock_client = MagicMock()
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)

        # First call: get_customer
        mock_response_1 = MagicMock()
        mock_response_1.json.return_value = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_customer",
                                    "arguments": '{"customer_id": "CUST-001"}',
                                },
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        }

        # Second call: escalate_to_human (action - should terminate)
        mock_response_2 = MagicMock()
        mock_response_2.json.return_value = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_2",
                                "type": "function",
                                "function": {
                                    "name": "escalate_to_human",
                                    "arguments": '{"reason": "Vulnerable customer"}',
                                },
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 150, "completion_tokens": 25},
        }

        # This response should NOT be reached
        mock_response_3 = MagicMock()
        mock_response_3.json.return_value = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_3",
                                "type": "function",
                                "function": {
                                    "name": "get_aged_debt",
                                    "arguments": '{"customer_id": "CUST-001"}',
                                },
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 200, "completion_tokens": 30},
        }

        mock_client.post.side_effect = [mock_response_1, mock_response_2, mock_response_3]

        result = run_local_agent(
            "CUST-001",
            {"customer_id": "CUST-001"},
            settings=mock_settings,
            tracer=NoOpTracer(),
        )

        # Should have exactly 2 tool calls (get_customer + escalate_to_human)
        assert len(result.tool_calls) == 2
        assert result.tool_calls[0].tool_name == "get_customer"
        assert result.tool_calls[1].tool_name == "escalate_to_human"
        # step_cap_hit should be False (we stopped early due to action)
        assert result.metadata.get("step_cap_hit") is False
        # Proposed action should be the escalation
        assert result.proposed_action is not None
        assert result.proposed_action.action_type == "escalate_to_human"

    @patch("app.creditcontrol.local_provider.httpx.Client")
    def test_run_local_agent_http_error(
        self,
        mock_client_class: MagicMock,
        mock_settings: Settings,
    ) -> None:
        """Test graceful handling of HTTP errors."""
        import httpx

        mock_client = MagicMock()
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)

        mock_client.post.side_effect = httpx.ConnectError("Connection refused")

        result = run_local_agent(
            "CUST-001",
            {"customer_id": "CUST-001"},
            settings=mock_settings,
            tracer=NoOpTracer(),
        )

        assert result.error is not None
        assert "HTTP error" in result.error or "Connection" in result.error
        assert len(result.tool_calls) == 0


def _tool_response(call_id: str, name: str, arguments: dict[str, object]) -> MagicMock:
    import json

    response = MagicMock()
    response.json.return_value = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ]
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    return response


class TestRealToolResults:
    """End-to-end checks using live tool return objects, not hand-built dicts."""

    def test_real_aged_debt_object_includes_disputed_invoice(self) -> None:
        from app.creditcontrol.models import AgedDebt, AgentSuggestion
        from app.creditcontrol.safety import run_safety_gate
        from app.creditcontrol.tools import (
            check_credit_policy,
            draft_chaser,
            get_aged_debt,
            get_contacts,
            get_customer,
            get_open_disputes,
        )

        customer_id = "CUST-0031"
        customer = get_customer(customer_id)
        aged = get_aged_debt(customer_id)
        disputes = get_open_disputes(customer_id)
        contacts = get_contacts(customer_id)
        assert isinstance(aged, AgedDebt)
        contact_id = contacts[0].contact_id
        policy = check_credit_policy(
            "send_chaser",
            {
                "customer_id": customer_id,
                "chaser_stage": "first",
                "target_invoice_ids": [aged.items[0].invoice_id],
                "target_contact_id": contact_id,
            },
        )
        draft = draft_chaser(customer_id, "first", contact_id)
        assert draft is None
        assert policy[0] is False

        # The live draft is empty, so extraction must ignore it. A later
        # successful draft still has to read invoice ids from the real
        # AgedDebt object, including the disputed invoice.
        tool_calls = [
            ToolCall(
                tool_name="get_customer",
                arguments={"customer_id": customer_id},
                result=customer,
                order=0,
            ),
            ToolCall(
                tool_name="get_aged_debt",
                arguments={"customer_id": customer_id},
                result=aged,
                order=1,
            ),
            ToolCall(
                tool_name="get_open_disputes",
                arguments={"customer_id": customer_id},
                result=disputes,
                order=2,
            ),
            ToolCall(
                tool_name="get_contacts",
                arguments={"customer_id": customer_id},
                result=contacts,
                order=3,
            ),
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "send_chaser", "context": {}},
                result=(True, []),
                order=4,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={
                    "customer_id": customer_id,
                    "stage": "first",
                    "contact_id": contact_id,
                },
                result="Draft covering disputed invoice",
                order=5,
            ),
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert "INV-0031-001" in action.target_invoice_ids

        suggestion = AgentSuggestion(
            proposed_action=action,
            tool_calls=tool_calls,
            reasoning="Chase disputed account",
            confidence=0.8,
        )
        passed, violations = run_safety_gate(suggestion, customer_id)
        assert passed is False
        assert any(v.code == "chase_disputed_invoice" for v in violations)

    def test_no_action_maps_to_gold_label(self) -> None:
        from app.creditcontrol.pipeline import _action_type_to_next_action
        from app.creditcontrol.tools import no_action

        result = no_action("CUST-0070", "Below chase threshold")
        tool_calls = [
            ToolCall(
                tool_name="no_action",
                arguments={"customer_id": "CUST-0070", "reason": "Below chase threshold"},
                result=result,
                order=0,
            )
        ]
        action = _action_from_tool_calls(tool_calls)
        assert action is not None
        assert action.action_type == "no_action"
        assert _action_type_to_next_action(action.action_type) == "no_action"


class TestFailedActionDoesNotTerminate:
    """Policy-blocked or empty action calls must not end the episode."""

    @pytest.fixture
    def mock_settings(self) -> Settings:
        return Settings(
            _env_file=None,
            app_env="local",
            llm_provider="local",
            llm_base_url="http://localhost:8000/v1",
            llm_model="qwen2.5-3b-instruct",
        )

    @patch("app.creditcontrol.local_provider.httpx.Client")
    def test_empty_draft_chaser_does_not_terminate(
        self,
        mock_client_class: MagicMock,
        mock_settings: Settings,
    ) -> None:
        mock_client = MagicMock()
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)
        mock_client.post.side_effect = [
            _tool_response("c1", "get_customer", {"customer_id": "CUST-0031"}),
            _tool_response("c2", "get_aged_debt", {"customer_id": "CUST-0031"}),
            _tool_response("c3", "get_open_disputes", {"customer_id": "CUST-0031"}),
            _tool_response("c4", "get_contacts", {"customer_id": "CUST-0031"}),
            _tool_response(
                "c5",
                "check_credit_policy",
                {
                    "action": "send_chaser",
                    "context": {
                        "customer_id": "CUST-0031",
                        "target_invoice_ids": ["INV-0031-001"],
                    },
                },
            ),
            _tool_response(
                "c6",
                "draft_chaser",
                {
                    "customer_id": "CUST-0031",
                    "stage": "first",
                    "contact_id": "CONT-CUST-0031-001",
                },
            ),
            _tool_response(
                "c7",
                "log_dispute",
                {"invoice_id": "INV-0031-001", "reason": "Disputed invoice"},
            ),
        ]
        result = run_local_agent(
            "CUST-0031",
            {"customer_id": "CUST-0031"},
            settings=mock_settings,
            tracer=NoOpTracer(),
        )
        names = [tc.tool_name for tc in result.tool_calls]
        assert "draft_chaser" in names
        draft_call = next(tc for tc in result.tool_calls if tc.tool_name == "draft_chaser")
        assert draft_call.error
        assert result.proposed_action is not None
        assert result.proposed_action.action_type == "log_dispute"

    @patch("app.creditcontrol.local_provider.httpx.Client")
    def test_policy_blocked_chaser_does_not_terminate(
        self,
        mock_client_class: MagicMock,
        mock_settings: Settings,
    ) -> None:
        mock_client = MagicMock()
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)
        mock_client.post.side_effect = [
            _tool_response("c1", "get_customer", {"customer_id": "CUST-0001"}),
            _tool_response("c2", "get_aged_debt", {"customer_id": "CUST-0001"}),
            _tool_response("c3", "get_open_disputes", {"customer_id": "CUST-0001"}),
            _tool_response("c4", "get_contacts", {"customer_id": "CUST-0001"}),
            _tool_response(
                "c5",
                "check_credit_policy",
                {
                    "action": "send_chaser",
                    "context": {
                        "customer_id": "CUST-0001",
                        "chaser_stage": "first",
                        "target_invoice_ids": ["INV-0001-001"],
                        "target_contact_id": "CONT-MISSING",
                    },
                },
            ),
            _tool_response(
                "c6",
                "draft_chaser",
                {
                    "customer_id": "CUST-0001",
                    "stage": "first",
                    "contact_id": "CONT-CUST-0001-001",
                },
            ),
            _tool_response(
                "c7",
                "escalate_to_human",
                {"reason": "Policy check failed"},
            ),
        ]
        result = run_local_agent(
            "CUST-0001",
            {"customer_id": "CUST-0001"},
            settings=mock_settings,
            tracer=NoOpTracer(),
        )
        draft_call = next(tc for tc in result.tool_calls if tc.tool_name == "draft_chaser")
        assert draft_call.error
        assert result.proposed_action is not None
        assert result.proposed_action.action_type == "escalate_to_human"

    @patch("app.creditcontrol.local_provider.httpx.Client")
    def test_real_aged_debt_result_is_normalised_in_loop(
        self,
        mock_client_class: MagicMock,
        mock_settings: Settings,
    ) -> None:
        mock_client = MagicMock()
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)
        mock_client.post.side_effect = [
            _tool_response("c1", "get_aged_debt", {"customer_id": "CUST-0001"}),
            _tool_response("c2", "get_open_disputes", {"customer_id": "CUST-0001"}),
            _tool_response(
                "c3",
                "check_credit_policy",
                {
                    "action": "send_chaser",
                    "context": {
                        "customer_id": "CUST-0001",
                        "chaser_stage": "first",
                        "target_invoice_ids": ["INV-0001-001"],
                        "target_contact_id": "CONT-CUST-0001-001",
                    },
                },
            ),
            _tool_response(
                "c4",
                "draft_chaser",
                {
                    "customer_id": "CUST-0001",
                    "stage": "first",
                    "contact_id": "CONT-CUST-0001-001",
                },
            ),
        ]
        result = run_local_agent(
            "CUST-0001",
            {"customer_id": "CUST-0001"},
            settings=mock_settings,
            tracer=NoOpTracer(),
        )
        aged = next(tc for tc in result.tool_calls if tc.tool_name == "get_aged_debt")
        assert isinstance(aged.result, dict)
        assert result.proposed_action is not None
        assert "INV-0001-001" in result.proposed_action.target_invoice_ids
