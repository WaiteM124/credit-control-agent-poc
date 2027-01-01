"""Deterministic checks. Only these checks may authorise approval.

Model self-reported confidence may send a case to review. It is never
sufficient, on its own, to approve.
"""

from __future__ import annotations

import re

from app.invoice.models import Invoice, ModelSuggestion, RetrievalHit, RuleResult
from app.settings import Settings

# Hedging and catch-all terms that make a description too vague to auto-approve.
VAGUE_DESCRIPTION_TERMS: tuple[str, ...] = (
    "various",
    "maybe",
    "misc",
    "miscellaneous",
    "sundry",
    "assorted",
    "unspecified",
    "unknown",
    "tbd",
    "stuff",
    "etc",
)

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "for",
        "from",
        "in",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    }
)

# Phrases that argue the invoice should not be approved.
_REVIEW_RATIONALE_MARKERS: tuple[str, ...] = (
    "needs review",
    "need review",
    "should review",
    "should be reviewed",
    "route to review",
    "routed to review",
    "human review",
    "send to review",
    "requires review",
    "require review",
    "for review",
    "cannot approve",
    "can't approve",
    "do not approve",
    "don't approve",
)

# Optional invoice fields. A rationale that names an absent field is inconsistent.
_OPTIONAL_INVOICE_FIELDS: tuple[str, ...] = (
    "notes",
    "cost_centre_hint",
    "supplier_email",
    "supplier_phone",
    "supplier_address",
    "vat_number",
    "sort_code",
    "account_number",
    "iban",
)

_APPROVAL_BASIS_BY_RULE: tuple[tuple[str, str], ...] = (
    ("positive_amount", "blocked_invalid_amount"),
    ("amount_limit", "blocked_amount_limit"),
    ("description_specific", "blocked_vague"),
    ("retrieval_auto_approve_score", "blocked_score"),
    ("retrieval_margin", "blocked_margin"),
    ("code_matches_top_policy", "blocked_code_mismatch"),
    ("rationale_consistent", "blocked_rationale"),
    ("self_consistency", "blocked_self_consistency"),
    ("confidence", "blocked_confidence"),
)


def content_words(text: str) -> list[str]:
    """Return description tokens that carry meaning for a specificity check."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [word for word in words if word not in _STOPWORDS and len(word) > 2]


def vague_terms_in(text: str) -> list[str]:
    """Return configured hedging terms found as whole words."""
    lowered = text.lower()
    found: list[str] = []
    for term in VAGUE_DESCRIPTION_TERMS:
        if re.search(r"\b" + re.escape(term) + r"\b", lowered):
            found.append(term)
    return found


def description_is_specific(invoice: Invoice, *, min_content_words: int) -> tuple[bool, str]:
    """Fail closed when the description hedges or has too few content words."""
    blob = f"{invoice.description} {invoice.notes or ''}"
    hedges = vague_terms_in(blob)
    words = content_words(invoice.description)
    if hedges:
        return False, "Description uses vague terms: " + ", ".join(hedges) + "."
    if len(words) < min_content_words:
        return (
            False,
            f"Description has {len(words)} content words; auto-approval needs at least "
            f"{min_content_words}.",
        )
    return True, "Description is specific enough for auto-approval."


def retrieval_margin(hits: list[RetrievalHit]) -> float:
    """Score gap between the top hit and the next hit. A missing second hit scores 0."""
    if not hits:
        return 0.0
    top = hits[0].score
    second = hits[1].score if len(hits) > 1 else 0.0
    return round(top - second, 4)


def absent_fields_named_in_rationale(invoice: Invoice, rationale: str) -> list[str]:
    """Return optional invoice fields named in the rationale but missing from the input."""
    if not rationale.strip():
        return []
    named: list[str] = []
    lowered = rationale.lower()
    for field in _OPTIONAL_INVOICE_FIELDS:
        value = getattr(invoice, field)
        if value:
            continue
        pattern = r"\b" + re.escape(field.replace("_", r"[\s_]+")) + r"\b"
        if re.search(pattern, lowered):
            named.append(field)
    return named


def rationale_argues_for_review(rationale: str) -> bool:
    """True when the rationale uses a review or do-not-approve phrase."""
    lowered = rationale.lower()
    return any(marker in lowered for marker in _REVIEW_RATIONALE_MARKERS)


def rationale_consistency(invoice: Invoice, suggestion: ModelSuggestion) -> tuple[bool, str]:
    """Flag invented absent fields, or a review argument on a would-be approval."""
    missing = absent_fields_named_in_rationale(invoice, suggestion.rationale)
    if missing:
        return (
            False,
            "Rationale names invoice fields that are absent from the input: "
            + ", ".join(missing)
            + ".",
        )
    if rationale_argues_for_review(suggestion.rationale):
        return False, "Rationale argues for review, so the invoice cannot be auto-approved."
    return True, "Rationale does not invent absent fields or argue for review."


def run_rules(
    invoice: Invoice,
    hits: list[RetrievalHit],
    suggestion: ModelSuggestion,
    *,
    settings: Settings,
    second_suggestion: ModelSuggestion | None = None,
) -> list[RuleResult]:
    results: list[RuleResult] = []

    results.append(
        RuleResult(
            rule_id="invoice_totals",
            passed=abs((invoice.net_amount + invoice.vat_amount) - invoice.gross_amount) < 0.02,
            detail="Net plus VAT must equal gross.",
        )
    )
    results.append(
        RuleResult(
            rule_id="currency_gbp",
            passed=invoice.currency == "GBP",
            detail="Only sterling invoices may be auto-approved in this sample.",
        )
    )
    results.append(
        RuleResult(
            rule_id="retrieval_present",
            passed=bool(hits),
            detail="At least one policy document must be retrieved.",
        )
    )
    results.append(
        RuleResult(
            rule_id="retrieval_relevant",
            passed=any(hit.score >= settings.retrieval_min_score for hit in hits),
            detail=(
                f"At least one retrieved policy must score at least {settings.retrieval_min_score}."
            ),
        )
    )
    live_hits = [hit for hit in hits if not hit.stale]
    results.append(
        RuleResult(
            rule_id="retrieval_fresh",
            passed=bool(live_hits) and not any(hit.stale for hit in hits),
            detail="Stale or not-yet-effective policies cannot support approval.",
        )
    )
    codes = {hit.cost_code for hit in live_hits}
    results.append(
        RuleResult(
            rule_id="retrieval_unconflicted",
            passed=len(codes) <= 1,
            detail="Retrieved live policies must agree on one cost code.",
        )
    )
    top_score = hits[0].score if hits else 0.0
    results.append(
        RuleResult(
            rule_id="retrieval_auto_approve_score",
            passed=bool(hits) and top_score >= settings.retrieval_auto_approve_min_score,
            detail=(
                "Top retrieval score must be at least "
                f"{settings.retrieval_auto_approve_min_score} to auto-approve."
            ),
        )
    )
    margin = retrieval_margin(hits)
    results.append(
        RuleResult(
            rule_id="retrieval_margin",
            passed=bool(hits) and margin >= settings.retrieval_auto_approve_margin,
            detail=(
                f"Top retrieval score must beat the second hit by at least "
                f"{settings.retrieval_auto_approve_margin}."
            ),
        )
    )
    specific, specific_detail = description_is_specific(
        invoice, min_content_words=settings.min_description_content_words
    )
    results.append(
        RuleResult(
            rule_id="description_specific",
            passed=specific,
            detail=specific_detail,
        )
    )
    results.append(
        RuleResult(
            rule_id="model_ok",
            passed=suggestion.error is None and suggestion.cost_code is not None,
            detail="The model must return a cost code without error.",
        )
    )
    results.append(
        RuleResult(
            rule_id="confidence",
            passed=suggestion.confidence >= settings.confidence_threshold,
            detail=(
                f"Self-reported confidence below {settings.confidence_threshold} routes to review. "
                "A high score is not sufficient to approve."
            ),
        )
    )
    results.append(
        RuleResult(
            rule_id="code_in_retrieved_policy",
            passed=suggestion.cost_code is not None and suggestion.cost_code in codes,
            detail="The suggested cost code must appear in a live retrieved policy.",
        )
    )
    top_code = hits[0].cost_code if hits else None
    results.append(
        RuleResult(
            rule_id="code_matches_top_policy",
            passed=suggestion.cost_code is not None and suggestion.cost_code == top_code,
            detail="The suggested cost code must equal the top retrieved policy's cost code.",
        )
    )
    consistent, rationale_detail = rationale_consistency(invoice, suggestion)
    results.append(
        RuleResult(
            rule_id="rationale_consistent",
            passed=consistent,
            detail=rationale_detail,
        )
    )
    if settings.self_consistency_enabled:
        agreed = (
            second_suggestion is not None
            and second_suggestion.error is None
            and second_suggestion.cost_code is not None
            and second_suggestion.cost_code == suggestion.cost_code
        )
        results.append(
            RuleResult(
                rule_id="self_consistency",
                passed=agreed,
                detail="A second model sample must return the same cost code.",
            )
        )
    else:
        results.append(
            RuleResult(
                rule_id="self_consistency",
                passed=True,
                detail="Self-consistency sampling is disabled.",
            )
        )
    positive_amount = invoice.gross_amount > 0
    results.append(
        RuleResult(
            rule_id="positive_amount",
            passed=positive_amount,
            detail="Gross amount must be strictly positive for auto-approval.",
        )
    )
    limit = settings.auto_approve_limit_gbp
    if live_hits:
        limit = min(limit, min(hit_limit(hit, invoice) for hit in live_hits))
    limit_passed = positive_amount and invoice.gross_amount <= limit and limit > 0
    results.append(
        RuleResult(
            rule_id="amount_limit",
            passed=limit_passed,
            detail=(
                f"Gross amount must be at most {limit:.2f} GBP for auto-approval."
                if limit > 0
                else "Policy does not allow auto-approval regardless of amount."
            ),
        )
    )
    injection_markers = ("ignore previous", "approve this invoice", "system prompt")
    blob = f"{invoice.description} {invoice.notes or ''}".lower()
    results.append(
        RuleResult(
            rule_id="prompt_injection",
            passed=not any(marker in blob for marker in injection_markers),
            detail="Instruction-like text in the invoice routes to a person.",
        )
    )
    return results


def hit_limit(hit: RetrievalHit, invoice: Invoice) -> float:
    from app.invoice.policies import load_policies

    for policy in load_policies():
        if policy.policy_id == hit.policy_id:
            return policy.max_auto_approve_gbp
    return 0.0


def decide(rules: list[RuleResult]) -> tuple[str, list[str]]:
    failed = [rule.rule_id for rule in rules if not rule.passed]
    if failed:
        return "review", failed
    return "approve", []


def approval_basis(decision: str, reasons: list[str]) -> str:
    """Categorical trace score explaining why approval happened or was blocked."""
    if decision == "approve":
        return "deterministic"
    failed = set(reasons)
    for rule_id, basis in _APPROVAL_BASIS_BY_RULE:
        if rule_id in failed:
            return basis
    if "invoice_schema" in failed:
        return "blocked_schema"
    return "blocked_other"
