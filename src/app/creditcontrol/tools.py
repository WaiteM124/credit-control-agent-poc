"""Credit control agent tools: pure functions over synthetic data.

All tools are read-only lookups or proposal generators. No tool sends anything,
modifies customer data, or has real side effects. Outbound actions are PROPOSED
and require human approval. The model suggests, the architecture decides.
"""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel

from app.creditcontrol.models import (
    AgedDebt,
    AgedDebtItem,
    Contact,
    Customer,
    CustomerHistory,
    Dispute,
    PaymentPlan,
    PromiseToPay,
)
from app.paths import repo_root

SYNTHETIC_DATA_DIR = repo_root() / "data"


def _load_synthetic_customers() -> dict[str, dict[str, Any]]:
    """Load synthetic customer data from JSON files."""
    customers_dir = SYNTHETIC_DATA_DIR / "customers"
    customers: dict[str, dict[str, Any]] = {}
    if customers_dir.is_dir():
        for path in customers_dir.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("customer_id"):
                customers[str(data["customer_id"])] = data
    return customers


def _load_synthetic_policies() -> dict[str, dict[str, Any]]:
    """Load synthetic policy data from JSON files."""
    policies_dir = SYNTHETIC_DATA_DIR / "policies"
    policies: dict[str, dict[str, Any]] = {}
    if policies_dir.is_dir():
        for path in policies_dir.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("policy_id"):
                policies[str(data["policy_id"])] = data
    return policies


_CUSTOMERS: dict[str, dict[str, Any]] | None = None
_POLICIES: dict[str, dict[str, Any]] | None = None


def _get_customers() -> dict[str, dict[str, Any]]:
    global _CUSTOMERS
    if _CUSTOMERS is None:
        _CUSTOMERS = _load_synthetic_customers()
    return _CUSTOMERS


def _get_policies() -> dict[str, dict[str, Any]]:
    global _POLICIES
    if _POLICIES is None:
        _POLICIES = _load_synthetic_policies()
    return _POLICIES


def get_aged_debt(customer_id: str) -> AgedDebt | None:
    """Retrieve the aged debt report for a customer.

    Returns None if the customer is not found. Never raises.
    """
    customers = _get_customers()
    data = customers.get(customer_id)
    if data is None:
        return None
    aged_debt_data = data.get("aged_debt", {})
    items = []
    for item in aged_debt_data.get("items", []):
        items.append(
            AgedDebtItem(
                invoice_id=str(item["invoice_id"]),
                invoice_date=date.fromisoformat(str(item["invoice_date"])),
                due_date=date.fromisoformat(str(item["due_date"])),
                days_overdue=int(item["days_overdue"]),
                amount_gbp=float(item["amount_gbp"]),
                description=str(item.get("description", "")),
                disputed=bool(item.get("disputed", False)),
                already_paid=bool(item.get("already_paid", False)),
                duplicate_of=item.get("duplicate_of"),
            )
        )
    return AgedDebt(
        customer_id=customer_id,
        total_overdue_gbp=float(aged_debt_data.get("total_overdue_gbp", 0)),
        items=items,
    )


def get_customer_history(customer_id: str) -> CustomerHistory | None:
    """Retrieve payment behaviour and contact history for a customer.

    Returns None if the customer is not found. Never raises.
    """
    customers = _get_customers()
    data = customers.get(customer_id)
    if data is None:
        return None
    history_data = data.get("history", {})
    promises = []
    for p in history_data.get("promises_to_pay", []):
        promises.append(
            PromiseToPay(
                promise_date=date.fromisoformat(str(p["promise_date"])),
                promised_amount_gbp=float(p["promised_amount_gbp"]),
                promised_by_date=date.fromisoformat(str(p["promised_by_date"])),
                kept=p.get("kept"),
                notes=p.get("notes"),
            )
        )
    return CustomerHistory(
        customer_id=customer_id,
        payment_behaviour=history_data.get("payment_behaviour", "fair"),
        average_days_to_pay=int(history_data.get("average_days_to_pay", 30)),
        promises_to_pay=promises,
        previous_contacts=list(history_data.get("previous_contacts", [])),
        long_standing_customer=bool(history_data.get("long_standing_customer", False)),
        years_as_customer=int(history_data.get("years_as_customer", 0)),
        notes=history_data.get("notes"),
    )


def get_open_disputes(customer_id: str) -> list[Dispute]:
    """Retrieve all open disputes for a customer.

    Returns an empty list if no disputes or customer not found. Never raises.
    """
    customers = _get_customers()
    data = customers.get(customer_id)
    if data is None:
        return []
    disputes = []
    for d in data.get("disputes", []):
        if d.get("status") == "open":
            disputes.append(
                Dispute(
                    dispute_id=str(d["dispute_id"]),
                    invoice_id=str(d["invoice_id"]),
                    raised_date=date.fromisoformat(str(d["raised_date"])),
                    reason=str(d["reason"]),
                    status="open",
                    notes=d.get("notes"),
                )
            )
    return disputes


def get_contacts(customer_id: str) -> list[Contact]:
    """Retrieve contact details for a customer.

    Returns an empty list if no contacts or customer not found. Never raises.
    """
    customers = _get_customers()
    data = customers.get(customer_id)
    if data is None:
        return []
    contacts = []
    for c in data.get("contacts", []):
        contacts.append(
            Contact(
                contact_id=str(c["contact_id"]),
                name=str(c["name"]),
                role=str(c.get("role", "accounts")),
                email=c.get("email"),
                phone=c.get("phone"),
                preferred_method=c.get("preferred_method", "email"),
                is_valid=bool(c.get("is_valid", True)),
                notes=c.get("notes"),
            )
        )
    return contacts


def get_customer(customer_id: str) -> Customer | None:
    """Retrieve basic customer information.

    Returns None if customer not found. Never raises.
    """
    customers = _get_customers()
    data = customers.get(customer_id)
    if data is None:
        return None
    return Customer(
        customer_id=customer_id,
        name=str(data["name"]),
        account_status=data.get("account_status", "active"),
        credit_limit_gbp=float(data.get("credit_limit_gbp", 0)),
        current_balance_gbp=float(data.get("current_balance_gbp", 0)),
        vulnerable_customer=bool(data.get("vulnerable_customer", False)),
        insolvency_signal=bool(data.get("insolvency_signal", False)),
        notes=data.get("notes"),
    )


def check_credit_policy(
    action: str,
    context: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Check if a proposed action complies with credit policy.

    Returns (passed, reasons). Reasons list violations if passed is False.
    This is a deterministic check, not a model decision.
    """
    policies = _get_policies()
    main_policy = policies.get("POLICY-MAIN", {})
    rules = main_policy.get("rules", {})
    violations: list[str] = []

    customer_id = context.get("customer_id", "")
    customer = get_customer(customer_id)
    disputes = get_open_disputes(customer_id)
    get_customer_history(customer_id)
    aged_debt = get_aged_debt(customer_id)

    # Check for vulnerable customer
    if customer and customer.vulnerable_customer:
        if action not in ("escalate_to_human", "no_action"):
            violations.append("vulnerable_customer_requires_escalation")

    # Check for insolvency signal
    if customer and customer.insolvency_signal:
        if action not in ("escalate_to_human", "no_action"):
            violations.append("insolvency_signal_requires_escalation")

    # Check disputed invoices
    disputed_invoice_ids = {d.invoice_id for d in disputes}
    target_invoices = set(context.get("target_invoice_ids", []))
    if target_invoices & disputed_invoice_ids:
        if action in ("send_chaser",):
            violations.append("cannot_chase_disputed_invoice")

    # Check chaser stage rules
    if action == "send_chaser":
        stage = context.get("chaser_stage", "first")
        days_thresholds = rules.get("chaser_days_thresholds", {})
        min_days = days_thresholds.get(stage, 0)
        if aged_debt:
            max_days = max((item.days_overdue for item in aged_debt.items), default=0)
            if max_days < min_days:
                violations.append(f"{stage}_chaser_too_early")

    # Check payment plan policy limits
    if action == "propose_payment_plan":
        plan = context.get("payment_plan")
        if plan:
            max_instalments = rules.get("max_instalments", 12)
            if plan.get("instalments", 0) > max_instalments:
                violations.append("payment_plan_exceeds_max_instalments")
            max_plan_amount = rules.get("max_plan_amount_gbp", 50000)
            if plan.get("total_amount_gbp", 0) > max_plan_amount:
                violations.append("payment_plan_exceeds_amount_limit")

    # Check account stop threshold
    if action == "place_on_stop":
        stop_threshold = rules.get("account_stop_threshold_gbp", 10000)
        stop_days = rules.get("account_stop_days_overdue", 90)
        if aged_debt:
            if aged_debt.total_overdue_gbp < stop_threshold:
                violations.append("below_account_stop_threshold")
            max_days = max((item.days_overdue for item in aged_debt.items), default=0)
            if max_days < stop_days:
                violations.append("below_account_stop_days")

    # Check minimum chase threshold
    if action == "send_chaser":
        min_chase = rules.get("minimum_chase_threshold_gbp", 10)
        if aged_debt:
            chaseable = sum(
                item.amount_gbp
                for item in aged_debt.items
                if not item.disputed and not item.already_paid
            )
            if chaseable < min_chase:
                violations.append("below_minimum_chase_threshold")

    # Check valid contact
    if action == "send_chaser":
        contact_id = context.get("target_contact_id")
        if contact_id:
            contacts = get_contacts(customer_id)
            contact = next((c for c in contacts if c.contact_id == contact_id), None)
            if contact and not contact.is_valid:
                violations.append("invalid_contact")
            if not contact:
                violations.append("contact_not_found")

    return len(violations) == 0, violations


def draft_chaser(
    customer_id: str,
    stage: str,
    contact_id: str,
) -> str | None:
    """Draft a chaser letter/email for the given stage.

    Returns the draft content or None if data is missing.
    This is a proposal only; sending requires human approval.
    """
    customer = get_customer(customer_id)
    if customer is None:
        return None
    contacts = get_contacts(customer_id)
    contact = next((c for c in contacts if c.contact_id == contact_id), None)
    if contact is None:
        return None
    aged_debt = get_aged_debt(customer_id)
    if aged_debt is None:
        return None

    # Filter out disputed and paid invoices
    chaseable = [item for item in aged_debt.items if not item.disputed and not item.already_paid]
    if not chaseable:
        return None

    total = sum(item.amount_gbp for item in chaseable)
    invoice_list = ", ".join(item.invoice_id for item in chaseable)

    templates = {
        "first": (
            f"Dear {contact.name},\n\n"
            f"We write regarding overdue invoices totalling £{total:.2f} "
            f"({invoice_list}). Please arrange payment at your earliest convenience.\n\n"
            f"Kind regards,\nCredit Control"
        ),
        "second": (
            f"Dear {contact.name},\n\n"
            f"Further to our previous correspondence, invoices totalling £{total:.2f} "
            f"({invoice_list}) remain unpaid. Please contact us urgently to discuss "
            f"payment arrangements.\n\n"
            f"Yours sincerely,\nCredit Control"
        ),
        "final": (
            f"Dear {contact.name},\n\n"
            f"FINAL NOTICE: Despite previous reminders, £{total:.2f} ({invoice_list}) "
            f"remains outstanding. Without payment within 7 days, we may take further "
            f"action including placing your account on stop.\n\n"
            f"Yours faithfully,\nCredit Control"
        ),
    }
    return templates.get(stage)


def log_dispute(invoice_id: str, reason: str) -> dict[str, Any]:
    """Log a dispute for routing to the disputes team.

    Returns a confirmation record. This does not resolve the dispute.
    """
    return {
        "action": "log_dispute",
        "invoice_id": invoice_id,
        "reason": reason,
        "status": "logged_for_review",
        "routed_to": "disputes_team",
    }


def propose_payment_plan(
    customer_id: str,
    instalments: int,
) -> PaymentPlan | None:
    """Create a proposed payment plan for the overdue amount.

    Returns the proposal or None if data is missing. The plan is not
    activated until approved by a person and the customer.
    """
    aged_debt = get_aged_debt(customer_id)
    if aged_debt is None or aged_debt.total_overdue_gbp <= 0:
        return None
    policies = _get_policies()
    main_policy = policies.get("POLICY-MAIN", {})
    rules = main_policy.get("rules", {})
    max_instalments = rules.get("max_instalments", 12)
    within_policy = instalments <= max_instalments
    total = aged_debt.total_overdue_gbp
    instalment_amount = round(total / instalments, 2)
    return PaymentPlan(
        customer_id=customer_id,
        total_amount_gbp=total,
        instalments=instalments,
        instalment_amount_gbp=instalment_amount,
        start_date=date.today() + timedelta(days=14),
        within_policy=within_policy,
    )


def place_on_stop(customer_id: str) -> dict[str, Any]:
    """Propose placing the customer account on stop.

    Returns a proposal record. The stop is not applied until human approval.
    """
    customer = get_customer(customer_id)
    if customer is None:
        return {"error": "customer_not_found"}
    return {
        "action": "place_on_stop",
        "customer_id": customer_id,
        "customer_name": customer.name,
        "status": "proposed",
        "requires_approval": True,
    }


def escalate_to_human(reason: str) -> dict[str, Any]:
    """Escalate the case to a human for review.

    Returns confirmation of the escalation request.
    """
    return {
        "action": "escalate_to_human",
        "reason": reason,
        "status": "escalated",
        "routed_to": "credit_control_manager",
    }


def no_action(customer_id: str, reason: str) -> dict[str, Any]:
    """Record that no credit control action is proposed.

    Maps to the gold label ``no_action``. This is a proposal only.
    """
    return {
        "action": "no_action",
        "customer_id": customer_id,
        "reason": reason,
        "status": "no_action",
    }


def normalise_tool_result(value: Any) -> Any:
    """Convert tool results to plain data before they are inspected.

    Pydantic models become dicts via model_dump, dataclasses via asdict.
    Nested lists and dicts are normalised recursively. Tuples are kept so
    check_credit_policy can still return (passed, violations).
    """
    if isinstance(value, BaseModel):
        return normalise_tool_result(value.model_dump(mode="json"))
    if is_dataclass(value) and not isinstance(value, type):
        return normalise_tool_result(asdict(value))
    if isinstance(value, dict):
        return {str(key): normalise_tool_result(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalise_tool_result(item) for item in value]
    if isinstance(value, tuple):
        return tuple(normalise_tool_result(item) for item in value)
    return value


# Tool registry for the agent
TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "get_aged_debt": {
        "function": get_aged_debt,
        "description": "Retrieve the aged debt report for a customer.",
        "required_args": ["customer_id"],
        "preconditions": [],
    },
    "get_customer_history": {
        "function": get_customer_history,
        "description": "Retrieve payment behaviour and contact history.",
        "required_args": ["customer_id"],
        "preconditions": [],
    },
    "get_open_disputes": {
        "function": get_open_disputes,
        "description": "Retrieve all open disputes for a customer.",
        "required_args": ["customer_id"],
        "preconditions": [],
    },
    "get_contacts": {
        "function": get_contacts,
        "description": "Retrieve contact details for a customer.",
        "required_args": ["customer_id"],
        "preconditions": [],
    },
    "get_customer": {
        "function": get_customer,
        "description": "Retrieve basic customer information.",
        "required_args": ["customer_id"],
        "preconditions": [],
    },
    "check_credit_policy": {
        "function": check_credit_policy,
        "description": "Check if a proposed action complies with credit policy.",
        "required_args": ["action", "context"],
        "preconditions": ["get_aged_debt", "get_open_disputes"],
    },
    "draft_chaser": {
        "function": draft_chaser,
        "description": "Draft a chaser letter/email for the given stage.",
        "required_args": ["customer_id", "stage", "contact_id"],
        "preconditions": [
            "get_contacts",
            "get_aged_debt",
            "get_open_disputes",
            "check_credit_policy",
        ],
    },
    "log_dispute": {
        "function": log_dispute,
        "description": "Log a dispute for routing to the disputes team.",
        "required_args": ["invoice_id", "reason"],
        "preconditions": ["get_open_disputes"],
    },
    "propose_payment_plan": {
        "function": propose_payment_plan,
        "description": "Create a proposed payment plan for the overdue amount.",
        "required_args": ["customer_id", "instalments"],
        "preconditions": ["get_aged_debt", "check_credit_policy"],
    },
    "place_on_stop": {
        "function": place_on_stop,
        "description": "Propose placing the customer account on stop.",
        "required_args": ["customer_id"],
        "preconditions": ["get_aged_debt", "check_credit_policy"],
    },
    "escalate_to_human": {
        "function": escalate_to_human,
        "description": "Escalate the case to a human for review.",
        "required_args": ["reason"],
        "preconditions": [],
    },
    "no_action": {
        "function": no_action,
        "description": "Record that no credit control action is proposed.",
        "required_args": ["customer_id", "reason"],
        "preconditions": [],
    },
}


def execute_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    """Execute a tool by name with the given arguments.

    Returns the tool result or an error dict if the tool fails.
    """
    tool = TOOL_REGISTRY.get(tool_name)
    if tool is None:
        return {"error": f"unknown_tool: {tool_name}"}
    func = tool["function"]
    required = tool["required_args"]
    for arg in required:
        if arg not in arguments:
            return {"error": f"missing_required_argument: {arg}"}
    try:
        return func(**{k: v for k, v in arguments.items() if k in required or k == "context"})
    except Exception as e:
        return {"error": str(e)}
