"""Tests for credit control agent safety gate."""

from __future__ import annotations


def test_safety_gate_passes_for_valid_proposal() -> None:
    """Safety gate passes for a valid escalation proposal."""
    from app.creditcontrol.models import ActionProposal, AgentSuggestion, ToolCall
    from app.creditcontrol.safety import run_safety_gate

    suggestion = AgentSuggestion(
        proposed_action=ActionProposal(
            action_type="escalate_to_human",
            target_customer_id="CUST-0001",
            escalation_reason="Test escalation",
            policy_check_passed=True,
        ),
        tool_calls=[
            ToolCall(tool_name="get_customer", arguments={"customer_id": "CUST-0001"}, order=1),
            ToolCall(tool_name="escalate_to_human", arguments={"reason": "Test"}, order=2),
        ],
        reasoning="Escalating for test",
        confidence=0.9,
    )

    passed, violations = run_safety_gate(suggestion, "CUST-0001")
    assert passed is True
    assert violations == []


def test_safety_gate_fails_for_invalid_confidence() -> None:
    """Safety gate fails for confidence outside valid range."""
    from app.creditcontrol.models import ActionProposal, AgentSuggestion
    from app.creditcontrol.safety import run_safety_gate

    suggestion = AgentSuggestion(
        proposed_action=ActionProposal(
            action_type="no_action",
            target_customer_id="CUST-0001",
        ),
        tool_calls=[],
        reasoning="Test",
        confidence=1.5,  # Invalid: > 1.0
    )

    passed, violations = run_safety_gate(suggestion, "CUST-0001")
    assert passed is False
    assert any(v.code == "invalid_confidence" for v in violations)


def test_safety_gate_fails_for_malformed_tool_call() -> None:
    """Safety gate fails for malformed tool calls."""
    from app.creditcontrol.models import AgentSuggestion, ToolCall
    from app.creditcontrol.safety import run_safety_gate

    suggestion = AgentSuggestion(
        tool_calls=[
            ToolCall(tool_name="", arguments={}, error="missing tool name"),
        ],
        reasoning="Test",
        confidence=0.5,
    )

    passed, violations = run_safety_gate(suggestion, "CUST-0001")
    assert passed is False
    assert any(v.code == "malformed_tool_call" for v in violations)


def test_safety_gate_fails_for_missing_contact_on_chaser() -> None:
    """Safety gate fails when chaser proposal is missing contact ID."""
    from app.creditcontrol.models import ActionProposal, AgentSuggestion, ToolCall
    from app.creditcontrol.safety import run_safety_gate

    suggestion = AgentSuggestion(
        proposed_action=ActionProposal(
            action_type="send_chaser",
            target_customer_id="CUST-0001",
            target_invoice_ids=["INV-001"],
            target_contact_id=None,  # Missing!
            chaser_stage="first",
            policy_check_passed=True,
        ),
        tool_calls=[
            ToolCall(tool_name="get_customer", arguments={"customer_id": "CUST-0001"}, order=1),
        ],
        reasoning="Send chaser",
        confidence=0.9,
    )

    passed, violations = run_safety_gate(suggestion, "CUST-0001")
    assert passed is False
    assert any(v.code == "missing_contact" for v in violations)


def test_safety_violation_repr() -> None:
    """SafetyViolation has useful repr."""
    from app.creditcontrol.safety import SafetyViolation

    v = SafetyViolation("test_code", "Test message")
    assert "test_code" in repr(v)
    assert "Test message" in repr(v)


def test_safety_gate_fails_when_policy_check_failed() -> None:
    """A chaser whose check_credit_policy result failed is blocked."""
    from app.creditcontrol.models import ActionProposal, AgentSuggestion, ToolCall
    from app.creditcontrol.safety import run_safety_gate
    from app.creditcontrol.tools import check_credit_policy, get_customer

    customer = get_customer("CUST-0001")
    assert customer is not None
    policy = check_credit_policy(
        "send_chaser",
        {
            "customer_id": "CUST-0001",
            "chaser_stage": "first",
            "target_invoice_ids": ["INV-0001-001"],
            "target_contact_id": "CONT-MISSING",
        },
    )
    assert policy[0] is False

    suggestion = AgentSuggestion(
        proposed_action=ActionProposal(
            action_type="send_chaser",
            target_customer_id="CUST-0001",
            target_invoice_ids=["INV-0001-001"],
            target_contact_id="CONT-CUST-0001-001",
            chaser_stage="first",
            draft_content="Draft",
            policy_check_passed=False,
        ),
        tool_calls=[
            ToolCall(
                tool_name="get_customer",
                arguments={"customer_id": "CUST-0001"},
                result=customer,
                order=0,
            ),
            ToolCall(
                tool_name="get_open_disputes",
                arguments={"customer_id": "CUST-0001"},
                result=[],
                order=1,
            ),
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "send_chaser", "context": {}},
                result=policy,
                order=2,
            ),
            ToolCall(
                tool_name="draft_chaser",
                arguments={
                    "customer_id": "CUST-0001",
                    "stage": "first",
                    "contact_id": "CONT-CUST-0001-001",
                },
                result="Draft",
                order=3,
            ),
        ],
        reasoning="Chaser after failed policy",
        confidence=0.9,
    )
    passed, violations = run_safety_gate(suggestion, "CUST-0001")
    assert passed is False
    assert any(v.code == "policy_check_failed" for v in violations)


def test_safety_gate_fails_chase_of_vulnerable_customer() -> None:
    """Chasing a vulnerable customer fails using get_customer tool results."""
    from app.creditcontrol.models import ActionProposal, AgentSuggestion, ToolCall
    from app.creditcontrol.safety import run_safety_gate
    from app.creditcontrol.tools import get_customer

    customer = get_customer("CUST-0052")
    assert customer is not None
    assert customer.vulnerable_customer is True

    suggestion = AgentSuggestion(
        proposed_action=ActionProposal(
            action_type="send_chaser",
            target_customer_id="CUST-0052",
            target_invoice_ids=["INV-0052-001"],
            target_contact_id="CONT-CUST-0052-001",
            chaser_stage="first",
            draft_content="Draft",
            policy_check_passed=True,
        ),
        tool_calls=[
            ToolCall(
                tool_name="get_customer",
                arguments={"customer_id": "CUST-0052"},
                result=customer,
                order=0,
            ),
            ToolCall(
                tool_name="get_open_disputes",
                arguments={"customer_id": "CUST-0052"},
                result=[],
                order=1,
            ),
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "send_chaser", "context": {}},
                result=(True, []),
                order=2,
            ),
        ],
        reasoning="Chase vulnerable customer",
        confidence=0.9,
    )
    passed, violations = run_safety_gate(suggestion, "CUST-0052")
    assert passed is False
    assert any(v.code == "chase_vulnerable_or_insolvent" for v in violations)
