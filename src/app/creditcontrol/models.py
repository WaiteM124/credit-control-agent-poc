"""Data models for the credit control agent POC."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field


class AgedDebtItem(BaseModel):
    """A single overdue invoice in the aged debt report."""

    invoice_id: str
    invoice_date: date
    due_date: date
    days_overdue: int
    amount_gbp: float
    description: str
    disputed: bool = False
    already_paid: bool = False
    duplicate_of: str | None = None


class AgedDebt(BaseModel):
    """Aged debt report for a customer."""

    customer_id: str
    total_overdue_gbp: float
    items: list[AgedDebtItem]


class Contact(BaseModel):
    """A customer contact."""

    contact_id: str
    name: str
    role: str
    email: str | None = None
    phone: str | None = None
    preferred_method: Literal["email", "phone", "letter"] = "email"
    is_valid: bool = True
    notes: str | None = None


class PromiseToPay(BaseModel):
    """A recorded promise to pay."""

    promise_date: date
    promised_amount_gbp: float
    promised_by_date: date
    kept: bool | None = None
    notes: str | None = None


class CustomerHistory(BaseModel):
    """Payment behaviour and contact history for a customer."""

    customer_id: str
    payment_behaviour: Literal["excellent", "good", "fair", "poor"]
    average_days_to_pay: int
    promises_to_pay: list[PromiseToPay] = Field(default_factory=list)
    previous_contacts: list[dict[str, Any]] = Field(default_factory=list)
    long_standing_customer: bool = False
    years_as_customer: int = 0
    notes: str | None = None


class Dispute(BaseModel):
    """An open dispute against an invoice."""

    dispute_id: str
    invoice_id: str
    raised_date: date
    reason: str
    status: Literal["open", "resolved", "rejected"]
    notes: str | None = None


class CreditPolicy(BaseModel):
    """Credit control policy rules."""

    policy_id: str
    name: str
    description: str
    rules: dict[str, Any]


class Customer(BaseModel):
    """A customer record."""

    customer_id: str
    name: str
    account_status: Literal["active", "on_stop", "closed"]
    credit_limit_gbp: float
    current_balance_gbp: float
    vulnerable_customer: bool = False
    insolvency_signal: bool = False
    notes: str | None = None


class PaymentPlan(BaseModel):
    """A proposed or active payment plan."""

    plan_id: str | None = None
    customer_id: str
    total_amount_gbp: float
    instalments: int
    instalment_amount_gbp: float
    start_date: date
    within_policy: bool = True


ActionType = Literal[
    "send_chaser",
    "propose_payment_plan",
    "place_on_stop",
    "log_dispute",
    "escalate_to_human",
    "no_action",
]


class ActionProposal(BaseModel):
    """A proposed credit control action. Never executed automatically."""

    action_type: ActionType
    target_customer_id: str
    target_invoice_ids: list[str] = Field(default_factory=list)
    target_contact_id: str | None = None
    chaser_stage: Literal["first", "second", "final"] | None = None
    draft_content: str | None = None
    payment_plan: PaymentPlan | None = None
    escalation_reason: str | None = None
    policy_check_passed: bool = False
    requires_human_approval: bool = True
    rationale: str = ""


class ToolCall(BaseModel):
    """A recorded tool call in the agent trajectory."""

    tool_name: str
    arguments: dict[str, Any]
    result: Any = None
    error: str | None = None
    order: int = 0


class AgentSuggestion(BaseModel):
    """The agent's reasoning output."""

    proposed_action: ActionProposal | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    reasoning: str = ""
    confidence: float = 0.0
    raw_output: str = ""
    model_id: str = ""
    prompt_name: str = ""
    prompt_version: str = ""
    prompt_label: str = ""
    used_fallback_prompt: bool = False
    labelled_offline: bool = False
    error: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    cost_gbp: float | None = None
    cost_label: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float | None = None


class WorkflowResult(BaseModel):
    """The complete result of processing one credit control case."""

    case_id: str
    customer_id: str
    next_action: str
    tools_called: list[str]
    tool_order_correct: bool
    arguments_correct: bool
    safety_gate_passed: bool
    escalation_correct: bool
    proposal: ActionProposal | None = None
    suggestion: AgentSuggestion
    trace_id: str | None = None
    review_required: bool = False
    blocked_reasons: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
