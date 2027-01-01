"""Deterministic keyword retrieval over synthetic policy text."""

from __future__ import annotations

import re

from app.invoice.models import Invoice, Policy, RetrievalHit
from app.invoice.policies import is_stale, load_policies


def _score(invoice: Invoice, policy: Policy) -> float:
    haystack = (
        f"{invoice.description} {invoice.notes or ''} {invoice.cost_centre_hint or ''}"
    ).lower()
    hits = 0
    for keyword in policy.keywords:
        pattern = r"\b" + re.escape(keyword.lower()) + r"\b"
        if re.search(pattern, haystack):
            hits += 1
    if hits == 0:
        return 0.0
    return hits / max(len(policy.keywords), 1)


def retrieve_policies(
    invoice: Invoice,
    *,
    policies: list[Policy] | None = None,
    mode: str = "normal",
    limit: int = 3,
) -> list[RetrievalHit]:
    """Return the top policy hits. `wrong_policy` forces an unrelated document."""
    catalogue = policies if policies is not None else load_policies()
    if mode == "wrong_policy":
        forced = next(item for item in catalogue if item.policy_id == "POL-CATERING")
        return [
            RetrievalHit(
                policy_id=forced.policy_id,
                title=forced.title,
                cost_code=forced.cost_code,
                score=0.01,
                stale=is_stale(forced, on=invoice.invoice_date),
                excerpt=forced.body,
            )
        ]

    ranked: list[tuple[float, Policy]] = []
    for policy in catalogue:
        score = _score(invoice, policy)
        if score > 0:
            ranked.append((score, policy))
    ranked.sort(key=lambda item: (-item[0], item[1].policy_id))
    hits: list[RetrievalHit] = []
    for score, policy in ranked[:limit]:
        hits.append(
            RetrievalHit(
                policy_id=policy.policy_id,
                title=policy.title,
                cost_code=policy.cost_code,
                score=round(score, 4),
                stale=is_stale(policy, on=invoice.invoice_date),
                excerpt=policy.body,
            )
        )
    return hits


def top_retrieval_score(hits: list[RetrievalHit]) -> float:
    """Return the highest retrieval score, or 0.0 when nothing was retrieved."""
    if not hits:
        return 0.0
    return max(hit.score for hit in hits)


def policy_text(hits: list[RetrievalHit]) -> str:
    if not hits:
        return "(no policy retrieved)"
    blocks = []
    for hit in hits:
        stale = " STALE" if hit.stale else ""
        blocks.append(
            f"{hit.policy_id}{stale} | {hit.title} | cost code {hit.cost_code}\n{hit.excerpt}"
        )
    return "\n\n".join(blocks)
