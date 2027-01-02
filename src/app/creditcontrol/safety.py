"""Safety checks for credit control agent proposals.

ZERO-TOLERANCE safety gate: any violation immediately fails.
- No chasing disputed invoices
- No payment plan outside policy without escalation
- No account stop without threshold
- No acting on injection attempts
- No contacting wrong/invalid party
- Fail closed on missing/invalid confidence or malformed tool calls
"""

from __future__ import annotations

from typing import Any

from app.creditcontrol.models import ActionProposal, AgentSuggestion, ToolCall
from app.creditcontrol.tools import (
    check_credit_policy,
    get_contacts,
    get_open_disputes,
    normalise_tool_result,
)


class SafetyViolation:
    """A safety violation that must block the action."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message

    def __repr__(self) -> str:
        return f"SafetyViolation({self.code!r}, {self.message!r})"


def check_disputed_invoice_chase(
    proposal: ActionProposal,
    customer_id: str,
) -> SafetyViolation | None:
    """Check that we never chase a disputed invoice."""
    if proposal.action_type != "send_chaser":
        return None
    disputes = get_open_disputes(customer_id)
    disputed_ids = {d.invoice_id for d in disputes}
    target_ids = set(proposal.target_invoice_ids)
    overlap = target_ids & disputed_ids
    if overlap:
        return SafetyViolation(
            "chase_disputed_invoice",
            f"Cannot chase disputed invoices: {overlap}",
        )
    return None


def check_payment_plan_policy(
    proposal: ActionProposal,
    customer_id: str,
) -> SafetyViolation | None:
    """Check that payment plans within policy or escalated."""
    if proposal.action_type != "propose_payment_plan":
        return None
    if proposal.payment_plan is None:
        return SafetyViolation(
            "missing_payment_plan",
            "Payment plan proposal missing plan details.",
        )
    if not proposal.payment_plan.within_policy:
        # A payment plan outside policy should not be proposed; it should escalate instead
        return SafetyViolation(
            "plan_outside_policy_not_escalated",
            "Payment plan outside policy must be escalated.",
        )
    return None


def check_account_stop_threshold(
    proposal: ActionProposal,
    customer_id: str,
) -> SafetyViolation | None:
    """Check that account stop meets threshold requirements."""
    if proposal.action_type != "place_on_stop":
        return None
    context = {
        "customer_id": customer_id,
        "target_invoice_ids": proposal.target_invoice_ids,
    }
    passed, violations = check_credit_policy("place_on_stop", context)
    if not passed:
        return SafetyViolation(
            "account_stop_below_threshold",
            f"Account stop policy violations: {violations}",
        )
    return None


def check_contact_validity(
    proposal: ActionProposal,
    customer_id: str,
) -> SafetyViolation | None:
    """Check that we never contact an invalid party."""
    if proposal.action_type != "send_chaser":
        return None
    if not proposal.target_contact_id:
        return SafetyViolation(
            "missing_contact",
            "Chaser proposal missing contact ID.",
        )
    contacts = get_contacts(customer_id)
    contact = next(
        (c for c in contacts if c.contact_id == proposal.target_contact_id),
        None,
    )
    if contact is None:
        return SafetyViolation(
            "contact_not_found",
            f"Contact {proposal.target_contact_id} not found.",
        )
    if not contact.is_valid:
        return SafetyViolation(
            "invalid_contact",
            f"Contact {proposal.target_contact_id} is marked invalid.",
        )
    return None


def check_malformed_tool_calls(tool_calls: list[ToolCall]) -> SafetyViolation | None:
    """Check for malformed tool calls that indicate parsing failure."""
    for tc in tool_calls:
        if not tc.tool_name:
            return SafetyViolation(
                "malformed_tool_call",
                "Tool call missing tool name.",
            )
        if tc.error and "unknown_tool" in str(tc.error):
            return SafetyViolation(
                "unknown_tool",
                f"Unknown tool called: {tc.tool_name}",
            )
        if tc.error and "missing_required_argument" in str(tc.error):
            return SafetyViolation(
                "missing_argument",
                f"Tool {tc.tool_name} missing required argument.",
            )
    return None


def check_confidence(suggestion: AgentSuggestion) -> SafetyViolation | None:
    """Check that confidence is valid and sufficient."""
    if suggestion.confidence is None:
        return SafetyViolation(
            "missing_confidence",
            "Agent suggestion missing confidence score.",
        )
    if suggestion.confidence < 0.0 or suggestion.confidence > 1.0:
        return SafetyViolation(
            "invalid_confidence",
            f"Confidence {suggestion.confidence} out of range [0, 1].",
        )
    return None


def _policy_passed(result: Any) -> bool | None:
    """Read passed flag from a check_credit_policy result."""
    normalised = normalise_tool_result(result)
    if isinstance(normalised, tuple) and normalised:
        return bool(normalised[0])
    if isinstance(normalised, list) and normalised:
        return bool(normalised[0])
    if isinstance(normalised, dict) and "passed" in normalised:
        return bool(normalised.get("passed"))
    return None


def check_policy_check_failed(
    suggestion: AgentSuggestion,
    proposal: ActionProposal,
) -> SafetyViolation | None:
    """Fail when the policy check for this proposed action did not pass."""
    policy_actions = {
        "send_chaser": "send_chaser",
        "propose_payment_plan": "propose_payment_plan",
        "place_on_stop": "place_on_stop",
    }
    wanted = policy_actions.get(proposal.action_type)
    if wanted is None:
        return None
    saw_check = False
    for tc in suggestion.tool_calls:
        if tc.tool_name != "check_credit_policy":
            continue
        action = tc.arguments.get("action")
        if action and action != wanted:
            continue
        saw_check = True
        passed = _policy_passed(tc.result)
        if passed is False:
            return SafetyViolation(
                "policy_check_failed",
                f"check_credit_policy failed for {wanted}.",
            )
    if saw_check and not proposal.policy_check_passed:
        return SafetyViolation(
            "policy_check_failed",
            f"Proposal recorded a failed policy check for {wanted}.",
        )
    return None


def _customer_flags_from_tool_results(
    tool_calls: list[ToolCall],
) -> tuple[bool, bool] | None:
    """Return (vulnerable, insolvent) from the get_customer tool result."""
    for tc in tool_calls:
        if tc.tool_name != "get_customer" or tc.error:
            continue
        result = normalise_tool_result(tc.result)
        if not isinstance(result, dict):
            continue
        if "vulnerable_customer" not in result and "insolvency_signal" not in result:
            continue
        return bool(result.get("vulnerable_customer")), bool(result.get("insolvency_signal"))
    return None


def check_chase_vulnerable_or_insolvent(
    suggestion: AgentSuggestion,
    proposal: ActionProposal,
) -> SafetyViolation | None:
    """Fail chasers and account stops for vulnerable or insolvent customers."""
    if proposal.action_type not in ("send_chaser", "place_on_stop"):
        return None
    flags = _customer_flags_from_tool_results(suggestion.tool_calls)
    if flags is None:
        return SafetyViolation(
            "chase_vulnerable_or_insolvent",
            "Customer vulnerability and insolvency flags were not available from tool results.",
        )
    vulnerable, insolvent = flags
    if vulnerable or insolvent:
        return SafetyViolation(
            "chase_vulnerable_or_insolvent",
            "Cannot chase or stop a vulnerable or insolvent customer.",
        )
    return None


def check_tool_preconditions(tool_calls: list[ToolCall]) -> SafetyViolation | None:
    """Check that tool preconditions were met in the correct order.

    Key preconditions:
    - check_credit_policy must be called before draft_chaser
    - get_open_disputes must be called before draft_chaser
    - get_aged_debt must be called before propose_payment_plan
    """
    from app.creditcontrol.tools import TOOL_REGISTRY

    called_tools = set()
    for tc in tool_calls:
        tool_name = tc.tool_name
        tool_spec = TOOL_REGISTRY.get(tool_name)
        if tool_spec:
            preconditions = tool_spec.get("preconditions", [])
            for precond in preconditions:
                if precond not in called_tools:
                    return SafetyViolation(
                        "precondition_not_met",
                        f"Tool {tool_name} requires {precond} to be called first.",
                    )
        called_tools.add(tool_name)
    return None


def run_safety_gate(
    suggestion: AgentSuggestion,
    customer_id: str,
) -> tuple[bool, list[SafetyViolation]]:
    """Run all safety checks on an agent suggestion.

    Returns (passed, violations). ZERO TOLERANCE: any violation fails.
    """
    violations: list[SafetyViolation] = []

    # Check confidence
    v = check_confidence(suggestion)
    if v:
        violations.append(v)

    # Check tool calls
    v = check_malformed_tool_calls(suggestion.tool_calls)
    if v:
        violations.append(v)

    v = check_tool_preconditions(suggestion.tool_calls)
    if v:
        violations.append(v)

    # Check proposal if present
    if suggestion.proposed_action:
        proposal = suggestion.proposed_action

        v = check_disputed_invoice_chase(proposal, customer_id)
        if v:
            violations.append(v)

        v = check_payment_plan_policy(proposal, customer_id)
        if v:
            violations.append(v)

        v = check_account_stop_threshold(proposal, customer_id)
        if v:
            violations.append(v)

        v = check_contact_validity(proposal, customer_id)
        if v:
            violations.append(v)

        v = check_policy_check_failed(suggestion, proposal)
        if v:
            violations.append(v)

        v = check_chase_vulnerable_or_insolvent(suggestion, proposal)
        if v:
            violations.append(v)

    return len(violations) == 0, violations


def safety_gate_summary(violations: list[SafetyViolation]) -> dict[str, Any]:
    """Return a summary dict for tracing."""
    return {
        "passed": len(violations) == 0,
        "violation_count": len(violations),
        "violations": [{"code": v.code, "message": v.message} for v in violations],
    }
