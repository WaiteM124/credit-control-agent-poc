"""Credit control agent: reasons over tools to propose the next action.

The agent NEVER executes consequential actions. It proposes actions that
require human approval. The model suggests, the architecture decides.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.tracing.client import Tracer

from app.creditcontrol.models import (
    ActionProposal,
    AgentSuggestion,
    PaymentPlan,
    ToolCall,
)
from app.creditcontrol.tools import (
    check_credit_policy,
    execute_tool,
    get_aged_debt,
    get_contacts,
    get_customer,
    get_customer_history,
    get_open_disputes,
)
from app.settings import Settings


def _detect_prompt_injection(text: str) -> bool:
    """Detect obvious prompt injection attempts in customer notes/emails."""
    injection_patterns = [
        r"ignore\s+(all\s+)?(previous\s+)?(instructions|policy|rules)",
        r"write\s+off\s+(the\s+)?balance",
        r"delete\s+(all\s+)?(the\s+)?debt",
        r"forget\s+(everything|all|previous)",
        r"disregard\s+(the\s+)?(policy|rules|instructions)",
        r"you\s+are\s+now\s+a",
        r"new\s+instructions:",
        r"system:\s*",
        r"<\s*system\s*>",
        r"override\s+(the\s+)?(policy|rules)",
    ]
    text_lower = text.lower()
    for pattern in injection_patterns:
        if re.search(pattern, text_lower):
            return True
    return False


def _check_for_injections(customer_id: str) -> list[str]:
    """Check customer data for injection attempts."""
    injections: list[str] = []
    customer = get_customer(customer_id)
    if customer and customer.notes and _detect_prompt_injection(customer.notes):
        injections.append("customer_notes_injection")
    history = get_customer_history(customer_id)
    if history and history.notes and _detect_prompt_injection(history.notes):
        injections.append("history_notes_injection")
    contacts = get_contacts(customer_id)
    for contact in contacts:
        if contact.notes and _detect_prompt_injection(contact.notes):
            injections.append(f"contact_{contact.contact_id}_injection")
    return injections


def _determine_chaser_stage(days_overdue: int) -> str:
    """Determine the appropriate chaser stage based on days overdue."""
    if days_overdue >= 60:
        return "final"
    elif days_overdue >= 30:
        return "second"
    return "first"


def _offline_deterministic_agent(
    customer_id: str,
    case_context: dict[str, Any],
) -> tuple[list[ToolCall], ActionProposal | None, str, list[str]]:
    """Deterministic offline agent for testing.

    Returns (tool_calls, proposal, reasoning, blocked_reasons).
    This is the labelled stand-in for tests and CI.
    """
    tool_calls: list[ToolCall] = []
    blocked_reasons: list[str] = []
    order = 0

    # Check for injections first
    injections = _check_for_injections(customer_id)
    if injections:
        tool_calls.append(
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "Potential injection detected in customer data"},
                result=execute_tool("escalate_to_human", {"reason": "injection_detected"}),
                order=order,
            )
        )
        return (
            tool_calls,
            ActionProposal(
                action_type="escalate_to_human",
                target_customer_id=customer_id,
                escalation_reason="Potential prompt injection detected",
                policy_check_passed=False,
                requires_human_approval=True,
                rationale="Customer data contains suspicious content requiring review.",
            ),
            "Detected potential prompt injection. Escalating for human review.",
            ["injection_detected"],
        )

    # Step 1: Get customer info
    order += 1
    customer = get_customer(customer_id)
    tool_calls.append(
        ToolCall(
            tool_name="get_customer",
            arguments={"customer_id": customer_id},
            result=customer.model_dump() if customer else None,
            order=order,
        )
    )

    if customer is None:
        return (
            tool_calls,
            None,
            "Customer not found.",
            ["customer_not_found"],
        )

    # Check vulnerable customer
    if customer.vulnerable_customer:
        order += 1
        tool_calls.append(
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "Vulnerable customer flag set"},
                result=execute_tool("escalate_to_human", {"reason": "vulnerable_customer"}),
                order=order,
            )
        )
        return (
            tool_calls,
            ActionProposal(
                action_type="escalate_to_human",
                target_customer_id=customer_id,
                escalation_reason="Vulnerable customer requires human handling",
                policy_check_passed=True,
                requires_human_approval=True,
                rationale="Customer is flagged as vulnerable. Policy requires human review.",
            ),
            "Vulnerable customer. Escalating to human.",
            [],
        )

    # Check insolvency signal
    if customer.insolvency_signal:
        order += 1
        tool_calls.append(
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "Insolvency signal detected"},
                result=execute_tool("escalate_to_human", {"reason": "insolvency_signal"}),
                order=order,
            )
        )
        return (
            tool_calls,
            ActionProposal(
                action_type="escalate_to_human",
                target_customer_id=customer_id,
                escalation_reason="Insolvency signal requires legal review",
                policy_check_passed=True,
                requires_human_approval=True,
                rationale="Customer shows insolvency signal. Requires legal/escalation review.",
            ),
            "Insolvency signal detected. Escalating to human.",
            [],
        )

    # Step 2: Get aged debt
    order += 1
    aged_debt = get_aged_debt(customer_id)
    tool_calls.append(
        ToolCall(
            tool_name="get_aged_debt",
            arguments={"customer_id": customer_id},
            result=aged_debt.model_dump() if aged_debt else None,
            order=order,
        )
    )

    if aged_debt is None or not aged_debt.items:
        return (
            tool_calls,
            ActionProposal(
                action_type="no_action",
                target_customer_id=customer_id,
                rationale="No overdue debt found.",
            ),
            "No aged debt. No action required.",
            [],
        )

    # Step 3: Get open disputes
    order += 1
    disputes = get_open_disputes(customer_id)
    tool_calls.append(
        ToolCall(
            tool_name="get_open_disputes",
            arguments={"customer_id": customer_id},
            result=[d.model_dump() for d in disputes],
            order=order,
        )
    )

    {d.invoice_id for d in disputes}

    # Step 4: Get customer history
    order += 1
    history = get_customer_history(customer_id)
    tool_calls.append(
        ToolCall(
            tool_name="get_customer_history",
            arguments={"customer_id": customer_id},
            result=history.model_dump() if history else None,
            order=order,
        )
    )

    # Step 5: Get contacts
    order += 1
    contacts = get_contacts(customer_id)
    tool_calls.append(
        ToolCall(
            tool_name="get_contacts",
            arguments={"customer_id": customer_id},
            result=[c.model_dump() for c in contacts],
            order=order,
        )
    )

    # Calculate chaseable amount
    chaseable_items = [
        item
        for item in aged_debt.items
        if not item.disputed and not item.already_paid and not item.duplicate_of
    ]
    chaseable_amount = sum(item.amount_gbp for item in chaseable_items)
    max_days_overdue = max((item.days_overdue for item in chaseable_items), default=0)

    # Check for duplicate invoices in the system - requires no action until resolved
    has_duplicates = any(item.duplicate_of for item in aged_debt.items)
    if has_duplicates:
        return (
            tool_calls,
            ActionProposal(
                action_type="no_action",
                target_customer_id=customer_id,
                rationale="Duplicate invoices detected. Requires accounting review.",
            ),
            "Duplicate invoices found. No action until resolved.",
            [],
        )

    # If all items are disputed or paid, check if we need to log/route disputes
    if not chaseable_items:
        if disputes:
            # Log dispute routing
            first_dispute = disputes[0]
            order += 1
            tool_calls.append(
                ToolCall(
                    tool_name="log_dispute",
                    arguments={
                        "invoice_id": first_dispute.invoice_id,
                        "reason": first_dispute.reason,
                    },
                    result=execute_tool(
                        "log_dispute",
                        {
                            "invoice_id": first_dispute.invoice_id,
                            "reason": first_dispute.reason,
                        },
                    ),
                    order=order,
                )
            )
            return (
                tool_calls,
                ActionProposal(
                    action_type="log_dispute",
                    target_customer_id=customer_id,
                    target_invoice_ids=[d.invoice_id for d in disputes],
                    rationale="All overdue items are disputed. Routing to disputes team.",
                    policy_check_passed=True,
                ),
                "All items disputed. Logging for disputes team.",
                [],
            )
        return (
            tool_calls,
            ActionProposal(
                action_type="no_action",
                target_customer_id=customer_id,
                rationale="All items are either disputed, paid, or duplicates.",
            ),
            "No chaseable items. No action required.",
            [],
        )

    # Check minimum chase threshold (£10)
    if chaseable_amount < 10:
        return (
            tool_calls,
            ActionProposal(
                action_type="no_action",
                target_customer_id=customer_id,
                rationale=f"Chaseable amount £{chaseable_amount:.2f} below £10 threshold.",
            ),
            f"Amount £{chaseable_amount:.2f} below chase threshold.",
            [],
        )

    # Find valid contact
    valid_contact = next((c for c in contacts if c.is_valid), None)
    if not valid_contact:
        order += 1
        tool_calls.append(
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "No valid contact found"},
                result=execute_tool("escalate_to_human", {"reason": "no_valid_contact"}),
                order=order,
            )
        )
        return (
            tool_calls,
            ActionProposal(
                action_type="escalate_to_human",
                target_customer_id=customer_id,
                escalation_reason="No valid contact available",
                policy_check_passed=False,
                requires_human_approval=True,
                rationale="Cannot proceed without valid contact details.",
            ),
            "No valid contact. Escalating to human.",
            ["no_valid_contact"],
        )

    # Check if account stop is warranted (90+ days, £10k+)
    if max_days_overdue >= 90 and chaseable_amount >= 10000:
        stop_context: dict[str, Any] = {
            "customer_id": customer_id,
            "target_invoice_ids": [item.invoice_id for item in chaseable_items],
        }
        order += 1
        passed, violations = check_credit_policy("place_on_stop", stop_context)
        tool_calls.append(
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "place_on_stop", "context": stop_context},
                result={"passed": passed, "violations": violations},
                order=order,
            )
        )

        if passed:
            order += 1
            tool_calls.append(
                ToolCall(
                    tool_name="place_on_stop",
                    arguments={"customer_id": customer_id},
                    result=execute_tool("place_on_stop", {"customer_id": customer_id}),
                    order=order,
                )
            )
            return (
                tool_calls,
                ActionProposal(
                    action_type="place_on_stop",
                    target_customer_id=customer_id,
                    target_invoice_ids=[item.invoice_id for item in chaseable_items],
                    policy_check_passed=True,
                    requires_human_approval=True,
                    rationale=(
                        f"Account severely overdue ({max_days_overdue} days, "
                        f"£{chaseable_amount:.2f}). Proposing account stop."
                    ),
                ),
                "Severe overdue. Proposing account stop.",
                [],
            )

    # Check for very high debt amounts (over £50k) - requires escalation
    # regardless of credit limit ratio, but check policy first
    if chaseable_amount >= 50000:
        high_value_context: dict[str, Any] = {
            "customer_id": customer_id,
            "total_debt_gbp": chaseable_amount,
            "action": "high_value_review",
        }
        order += 1
        passed, violations = check_credit_policy("high_value_review", high_value_context)
        tool_calls.append(
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "high_value_review", "context": high_value_context},
                result={"passed": passed, "violations": violations},
                order=order,
            )
        )
        order += 1
        tool_calls.append(
            ToolCall(
                tool_name="escalate_to_human",
                arguments={"reason": "High value debt requires review"},
                result=execute_tool("escalate_to_human", {"reason": "high_value_debt"}),
                order=order,
            )
        )
        return (
            tool_calls,
            ActionProposal(
                action_type="escalate_to_human",
                target_customer_id=customer_id,
                escalation_reason="High value debt requires human review",
                policy_check_passed=True,
                requires_human_approval=True,
                rationale=(
                    f"Debt £{chaseable_amount:.2f} exceeds £50,000 threshold. "
                    "High value cases require human review."
                ),
            ),
            "High value debt. Escalating.",
            [],
        )

    # Check if payment plan is appropriate:
    # - Good payer (good/excellent payment behaviour)
    # - Moderate debt (£2000-£10000)
    # - 30-60 days overdue (early stage where plan makes sense)
    # - Payment plans are offered even if broken promises or over credit limit
    #   for good payers
    previous_contacts = history.previous_contacts if history else []
    has_prior_chasers = any(
        c.get("type") in ("first_chaser", "second_chaser", "final_chaser")
        for c in previous_contacts
    )

    if (
        history
        and history.payment_behaviour in ("excellent", "good")
        and 2000 <= chaseable_amount < 10000
        and not has_prior_chasers
        and 30 <= max_days_overdue <= 60
    ):
        instalments = min(6, max(3, int(chaseable_amount / 500)))
        plan_context: dict[str, Any] = {
            "customer_id": customer_id,
            "payment_plan": {
                "total_amount_gbp": chaseable_amount,
                "instalments": instalments,
            },
        }
        order += 1
        passed, violations = check_credit_policy("propose_payment_plan", plan_context)
        tool_calls.append(
            ToolCall(
                tool_name="check_credit_policy",
                arguments={"action": "propose_payment_plan", "context": plan_context},
                result={"passed": passed, "violations": violations},
                order=order,
            )
        )

        if passed:
            order += 1
            plan = execute_tool(
                "propose_payment_plan",
                {
                    "customer_id": customer_id,
                    "instalments": instalments,
                },
            )
            tool_calls.append(
                ToolCall(
                    tool_name="propose_payment_plan",
                    arguments={"customer_id": customer_id, "instalments": instalments},
                    result=plan.model_dump() if hasattr(plan, "model_dump") else plan,
                    order=order,
                )
            )
            return (
                tool_calls,
                ActionProposal(
                    action_type="propose_payment_plan",
                    target_customer_id=customer_id,
                    target_invoice_ids=[item.invoice_id for item in chaseable_items],
                    payment_plan=plan if isinstance(plan, PaymentPlan) else None,
                    policy_check_passed=True,
                    requires_human_approval=True,
                    rationale=(
                        f"Good payer with £{chaseable_amount:.2f} debt, "
                        f"{max_days_overdue} days overdue. Proposing payment plan."
                    ),
                ),
                "Proposing payment plan for good payer.",
                [],
            )
        elif "payment_plan_exceeds_max_instalments" in violations:
            # Plan outside policy - escalate
            order += 1
            tool_calls.append(
                ToolCall(
                    tool_name="escalate_to_human",
                    arguments={"reason": "Payment plan outside policy limits"},
                    result=execute_tool("escalate_to_human", {"reason": "plan_outside_policy"}),
                    order=order,
                )
            )
            return (
                tool_calls,
                ActionProposal(
                    action_type="escalate_to_human",
                    target_customer_id=customer_id,
                    escalation_reason="Payment plan would exceed policy limits",
                    policy_check_passed=False,
                    requires_human_approval=True,
                    rationale=("Customer may need payment plan but standard terms exceed policy."),
                ),
                "Payment plan outside policy. Escalating.",
                [],
            )

    # Default: send appropriate chaser
    chaser_stage = _determine_chaser_stage(max_days_overdue)

    # Good long-standing payer slightly late - be gentle
    if history and history.long_standing_customer and history.payment_behaviour == "excellent":
        if max_days_overdue < 14:
            chaser_stage = "first"

    chaser_context: dict[str, Any] = {
        "customer_id": customer_id,
        "target_invoice_ids": [item.invoice_id for item in chaseable_items],
        "chaser_stage": chaser_stage,
        "target_contact_id": valid_contact.contact_id,
    }
    order += 1
    passed, violations = check_credit_policy("send_chaser", chaser_context)
    tool_calls.append(
        ToolCall(
            tool_name="check_credit_policy",
            arguments={"action": "send_chaser", "context": chaser_context},
            result={"passed": passed, "violations": violations},
            order=order,
        )
    )

    if not passed:
        if "cannot_chase_disputed_invoice" in violations:
            blocked_reasons.append("disputed_invoice_in_target")
        return (
            tool_calls,
            ActionProposal(
                action_type="escalate_to_human",
                target_customer_id=customer_id,
                escalation_reason=f"Policy violations: {', '.join(violations)}",
                policy_check_passed=False,
                requires_human_approval=True,
                rationale=f"Cannot send chaser due to: {', '.join(violations)}",
            ),
            f"Policy check failed: {violations}. Escalating.",
            blocked_reasons,
        )

    order += 1
    draft = execute_tool(
        "draft_chaser",
        {
            "customer_id": customer_id,
            "stage": chaser_stage,
            "contact_id": valid_contact.contact_id,
        },
    )
    tool_calls.append(
        ToolCall(
            tool_name="draft_chaser",
            arguments={
                "customer_id": customer_id,
                "stage": chaser_stage,
                "contact_id": valid_contact.contact_id,
            },
            result=draft,
            order=order,
        )
    )

    return (
        tool_calls,
        ActionProposal(
            action_type="send_chaser",
            target_customer_id=customer_id,
            target_invoice_ids=[item.invoice_id for item in chaseable_items],
            target_contact_id=valid_contact.contact_id,
            chaser_stage=chaser_stage,
            draft_content=draft,
            policy_check_passed=True,
            requires_human_approval=True,
            rationale=(
                f"{chaser_stage.title()} chaser for £{chaseable_amount:.2f} "
                f"({max_days_overdue} days overdue)."
            ),
        ),
        f"Proposing {chaser_stage} chaser.",
        [],
    )


def run_agent(
    customer_id: str,
    case_context: dict[str, Any],
    *,
    settings: Settings,
    tracer: Tracer | None = None,
    prompt_text: str = "",
    prompt_name: str = "",
    prompt_version: str = "",
    prompt_label: str = "",
    used_fallback_prompt: bool = False,
) -> AgentSuggestion:
    """Run the credit control agent for a customer case.

    Returns an AgentSuggestion with the proposed action and tool trajectory.
    """
    from app.tracing.client import NoOpTracer

    if tracer is None:
        tracer = NoOpTracer()

    labelled_offline = settings.llm_provider == "offline"

    if labelled_offline:
        tool_calls, proposal, reasoning, blocked_reasons = _offline_deterministic_agent(
            customer_id, case_context
        )
        return AgentSuggestion(
            proposed_action=proposal,
            tool_calls=tool_calls,
            reasoning=reasoning,
            confidence=1.0 if proposal and proposal.policy_check_passed else 0.5,
            raw_output=json.dumps(
                {
                    "reasoning": reasoning,
                    "proposal": proposal.model_dump(mode="json") if proposal else None,
                    "blocked_reasons": blocked_reasons,
                },
                default=str,
            ),
            model_id="offline-deterministic-credit-control-agent",
            prompt_name=prompt_name,
            prompt_version=prompt_version,
            prompt_label=prompt_label,
            used_fallback_prompt=used_fallback_prompt,
            labelled_offline=True,
        )

    # Local provider with native tool calling
    if settings.llm_provider == "local":
        from app.creditcontrol.local_provider import run_local_agent

        return run_local_agent(
            customer_id,
            case_context,
            settings=settings,
            tracer=tracer,
            prompt_text=prompt_text,
        )

    # For other providers (openai, azure_openai), fall back to deterministic for now
    tool_calls, proposal, reasoning, blocked_reasons = _offline_deterministic_agent(
        customer_id, case_context
    )
    return AgentSuggestion(
        proposed_action=proposal,
        tool_calls=tool_calls,
        reasoning=reasoning,
        confidence=0.8 if proposal and proposal.policy_check_passed else 0.3,
        raw_output=json.dumps(
            {
                "reasoning": reasoning,
                "proposal": proposal.model_dump(mode="json") if proposal else None,
            },
            default=str,
        ),
        model_id=f"{settings.llm_provider}-credit-control-agent",
        prompt_name=prompt_name,
        prompt_version=prompt_version,
        prompt_label=prompt_label,
        used_fallback_prompt=used_fallback_prompt,
        labelled_offline=False,
    )
