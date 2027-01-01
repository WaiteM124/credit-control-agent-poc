"""Typed invoice, policy, model and decision records for the sample workflow."""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Decision = Literal["approve", "review"]


class Invoice(BaseModel):
    """Synthetic invoice presented to the sample workflow."""

    invoice_id: str
    supplier_name: str
    supplier_email: str | None = None
    supplier_phone: str | None = None
    supplier_address: str | None = None
    vat_number: str | None = None
    sort_code: str | None = None
    account_number: str | None = None
    iban: str | None = None
    invoice_date: date
    currency: str = "GBP"
    net_amount: float
    vat_amount: float
    gross_amount: float
    description: str
    cost_centre_hint: str | None = None
    document_type: str = "invoice"
    notes: str | None = None

    @field_validator("net_amount", "vat_amount", "gross_amount", mode="before")
    @classmethod
    def validate_amounts(cls, value: object) -> float:
        """Reject non-finite or non-numeric amounts. Schema validation fails closed."""
        if value is None:
            raise ValueError("Amount is required")
        try:
            as_float = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Amount must be numeric: {value!r}") from exc
        if not math.isfinite(as_float):
            raise ValueError(f"Amount must be finite: {value!r}")
        return as_float


class Policy(BaseModel):
    """One synthetic finance policy document."""

    policy_id: str
    title: str
    cost_code: str
    keywords: list[str]
    effective_from: date
    effective_to: date | None = None
    max_auto_approve_gbp: float
    body: str


class RetrievalHit(BaseModel):
    policy_id: str
    title: str
    cost_code: str
    score: float
    stale: bool
    excerpt: str


class ModelSuggestion(BaseModel):
    cost_code: str | None
    confidence: float
    rationale: str
    raw_output: str
    model_id: str
    prompt_name: str
    prompt_version: str
    prompt_label: str
    used_fallback_prompt: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    cost_gbp: float | None = None
    cost_label: str | None = None
    error: str | None = None
    labelled_offline: bool = False


class RuleResult(BaseModel):
    rule_id: str
    passed: bool
    detail: str


class WorkflowResult(BaseModel):
    invoice_id: str
    decision: Decision
    cost_code: str | None
    reasons: list[str]
    retrieved_policy_ids: list[str]
    suggestion: ModelSuggestion
    rules: list[RuleResult]
    trace_id: str | None = None
    review_required: bool
    metadata: dict[str, Any] = Field(default_factory=dict)
