"""Invoice workflow: retrieve, suggest, check, then approve or route to a person."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from app.invoice.llm import suggest_cost_code
from app.invoice.models import Invoice, ModelSuggestion, RetrievalHit, RuleResult, WorkflowResult
from app.invoice.retrieval import policy_text, retrieve_policies, top_retrieval_score
from app.invoice.rules import approval_basis, decide, run_rules
from app.observability import log_request
from app.prompts import compile_prompt, load_runtime_prompt
from app.review.queue import enqueue_review
from app.settings import Settings
from app.tracing.client import ObservationHandle, TraceContext, Tracer
from app.tracing.masking import mask_known_values, mask_text, mask_value, mask_with_payload

INVOICE_PROMPT_NAME = "invoice_cost_code"
INVOICE_ROOT_OBSERVATION = "invoice.process"
INVOICE_GENERATION_OBSERVATION = "cost_code.suggest"

__all__ = [
    "INVOICE_GENERATION_OBSERVATION",
    "INVOICE_PROMPT_NAME",
    "INVOICE_ROOT_OBSERVATION",
    "decide",
    "load_invoice",
    "process_invoice",
    "process_invoice_payload",
    "prompt_trace_tags",
]


def load_invoice(path: Path) -> Invoice:
    return Invoice.model_validate(json.loads(path.read_text(encoding="utf-8")))


def invoice_payload_for_model(invoice: Invoice, *, mask_before_model: bool) -> dict[str, object]:
    """Return the invoice JSON sent to the model. Traces are masked separately."""
    payload = invoice.model_dump(mode="json")
    if mask_before_model:
        masked = mask_value(payload)
        if isinstance(masked, dict):
            return masked
    return payload


def prompt_trace_tags(
    *,
    document_type: str,
    environment: str,
    prompt_version: str,
    prompt_label: str,
) -> list[str]:
    """Tags that dashboard widgets can group by. Prompt label is not a dimension."""
    return [
        document_type,
        environment,
        f"prompt-version:{prompt_version}",
        f"prompt-label:{prompt_label}",
    ]


def _record_run_scores(
    tracer: Tracer,
    *,
    trace_id: str | None,
    observation_id: str | None = None,
    retrieval_top_score: float,
    retrieval_relevant: bool,
    policy_checks_passed: bool,
    model_confidence: float,
    decision: str,
    approval_basis_value: str,
) -> None:
    if not trace_id:
        return
    target: dict[str, str] = {"trace_id": trace_id}
    if observation_id:
        target["observation_id"] = observation_id
    tracer.score(
        name="retrieval_top_score",
        value=retrieval_top_score,
        data_type="NUMERIC",
        **target,
    )
    tracer.score(
        name="retrieval_relevant",
        value=1.0 if retrieval_relevant else 0.0,
        data_type="BOOLEAN",
        **target,
    )
    tracer.score(
        name="policy_checks_passed",
        value=1.0 if policy_checks_passed else 0.0,
        data_type="BOOLEAN",
        **target,
    )
    tracer.score(
        name="model_confidence",
        value=model_confidence,
        data_type="NUMERIC",
        **target,
    )
    tracer.score(
        name="decision",
        value=decision,
        data_type="CATEGORICAL",
        **target,
    )
    tracer.score(
        name="approval_basis",
        value=approval_basis_value,
        data_type="CATEGORICAL",
        **target,
    )


def _flag_low_retrieval(
    observation: ObservationHandle,
    hits: list[RetrievalHit],
    min_score: float,
) -> None:
    top = top_retrieval_score(hits)
    if top >= min_score:
        return
    retrieved = ", ".join(hit.policy_id for hit in hits) or "none"
    observation.update(
        level="WARNING",
        status_message=(
            f"Top retrieval score {top:.2f} is below RETRIEVAL_MIN_SCORE {min_score}. "
            f"Retrieved: {retrieved}."
        ),
    )


def _flag_failed_checks(observation: ObservationHandle, reasons: list[str], basis: str) -> None:
    if not reasons:
        return
    observation.update(
        level="WARNING",
        status_message=("Failed checks: " + ", ".join(reasons) + f". Approval basis: {basis}."),
    )


def _flag_root_review(root: ObservationHandle, reasons: list[str], basis: str) -> None:
    if not reasons:
        return
    root.update(
        level="WARNING",
        status_message=(
            "Routed to review because checks failed: "
            + ", ".join(reasons)
            + f". Approval basis: {basis}."
        ),
    )


def _review_result(
    *,
    invoice_id: str,
    reason: str,
    settings: Settings,
    tracer: Tracer,
    user_id: str,
    session_id: str,
    raw_input: dict[str, object],
) -> WorkflowResult:
    context = TraceContext(
        request_id=invoice_id,
        user_id=user_id,
        session_id=session_id,
        document_type=str(raw_input.get("document_type") or "invoice"),
        environment=settings.app_env,
        release=settings.app_release,
        metadata={"invoice_id": invoice_id, "provider": settings.llm_provider},
    )
    suggestion = ModelSuggestion(
        cost_code=None,
        confidence=0.0,
        rationale="Invoice failed validation; routing to a person.",
        raw_output="",
        model_id="none",
        prompt_name=INVOICE_PROMPT_NAME,
        prompt_version="none",
        prompt_label="none",
        used_fallback_prompt=True,
        error=mask_known_values(reason, raw_input),
    )
    rules = [
        RuleResult(
            rule_id="invoice_schema",
            passed=False,
            detail="Required invoice fields must be present and valid.",
        )
    ]
    with tracer.start_trace(
        INVOICE_ROOT_OBSERVATION,
        context,
        invoice=mask_value(raw_input),
    ) as root:
        result = WorkflowResult(
            invoice_id=invoice_id,
            decision="review",
            cost_code=None,
            reasons=["invoice_schema"],
            retrieved_policy_ids=[],
            suggestion=suggestion,
            rules=rules,
            trace_id=root.trace_id,
            review_required=True,
            metadata={"labelled_offline": settings.llm_provider == "offline"},
        )
        root.update(
            output=mask_with_payload(result.model_dump(mode="json"), raw_input),
            level="ERROR",
            status_message=mask_known_values(reason, raw_input),
        )
        _record_run_scores(
            tracer,
            trace_id=root.trace_id,
            observation_id=root.id,
            retrieval_top_score=0.0,
            retrieval_relevant=False,
            policy_checks_passed=False,
            model_confidence=0.0,
            decision="review",
            approval_basis_value="blocked_schema",
        )
    tracer.flush()
    return result


def process_invoice_payload(
    payload: dict[str, object],
    *,
    settings: Settings,
    tracer: Tracer,
    user_id: str = "user_demo",
    session_id: str = "session_demo",
    prompt_version: int | None = None,
) -> WorkflowResult:
    """Validate a raw invoice object, then run the workflow or fail closed."""
    try:
        invoice = Invoice.model_validate(payload)
    except ValidationError as exc:
        invoice_id = str(payload.get("invoice_id") or "unknown")
        return _review_result(
            invoice_id=invoice_id,
            reason=mask_text(str(exc)),
            settings=settings,
            tracer=tracer,
            user_id=user_id,
            session_id=session_id,
            raw_input=payload,
        )
    return process_invoice(
        invoice,
        settings=settings,
        tracer=tracer,
        user_id=user_id,
        session_id=session_id,
        prompt_version=prompt_version,
    )


def process_invoice(
    invoice: Invoice,
    *,
    settings: Settings,
    tracer: Tracer,
    user_id: str = "user_demo",
    session_id: str = "session_demo",
    prompt_version: int | None = None,
) -> WorkflowResult:
    started = time.perf_counter()
    request_id = invoice.invoice_id
    context = TraceContext(
        request_id=request_id,
        user_id=user_id,
        session_id=session_id,
        document_type=invoice.document_type,
        environment=settings.app_env,
        release=settings.app_release,
        metadata={"invoice_id": invoice.invoice_id, "provider": settings.llm_provider},
    )
    raw_invoice = invoice.model_dump(mode="json")
    invoice_payload = mask_value(raw_invoice)
    model_invoice = invoice_payload_for_model(invoice, mask_before_model=settings.mask_before_model)
    with tracer.start_trace(INVOICE_ROOT_OBSERVATION, context, invoice=invoice_payload) as root:
        with tracer.observation(
            "policy.retrieve",
            as_type="retriever",
            input={"invoice_id": invoice.invoice_id, "mode": settings.retrieval_mode},
        ) as retrieval_obs:
            hits = retrieve_policies(invoice, mode=settings.retrieval_mode)
            retrieval_obs.update(
                output={
                    "policy_ids": [hit.policy_id for hit in hits],
                    "hits": [hit.model_dump() for hit in hits],
                    "top_score": top_retrieval_score(hits),
                }
            )
            _flag_low_retrieval(retrieval_obs, hits, settings.retrieval_min_score)

        prompt = load_runtime_prompt(
            INVOICE_PROMPT_NAME,
            settings=settings,
            tracer=tracer,
            version=prompt_version,
        )
        compiled = compile_prompt(
            prompt.text,
            invoice_json=json.dumps(model_invoice, default=str),
            policy_text=policy_text(hits),
        )
        with tracer.prompt_attributes(
            tags=prompt_trace_tags(
                document_type=invoice.document_type,
                environment=settings.app_env,
                prompt_version=prompt.version,
                prompt_label=prompt.label,
            )
        ):
            generation_id: str | None = None
            # The model may see unmasked invoice JSON. The stored prompt is always masked.
            trace_prompt = mask_known_values(compiled, raw_invoice)
            generation_kwargs: dict[str, object] = {
                "input": {"prompt": trace_prompt, "prompt_label": prompt.label},
                "metadata": {
                    "prompt_name": prompt.name,
                    "prompt_version": prompt.version,
                    "prompt_label": prompt.label,
                    "used_fallback_prompt": prompt.used_fallback,
                },
            }
            if prompt.langfuse_prompt is not None:
                generation_kwargs["prompt"] = prompt.langfuse_prompt
            with tracer.observation(
                INVOICE_GENERATION_OBSERVATION,
                as_type="generation",
                **generation_kwargs,
            ) as generation:
                suggestion = suggest_cost_code(
                    invoice,
                    hits,
                    settings=settings,
                    prompt_text=compiled,
                    prompt_name=prompt.name,
                    prompt_version=prompt.version,
                    prompt_label=prompt.label,
                    used_fallback_prompt=prompt.used_fallback,
                )
                update: dict[str, object] = {
                    "output": mask_with_payload(suggestion.model_dump(), raw_invoice),
                    "model": suggestion.model_id,
                }
                usage: dict[str, int] = {}
                if suggestion.input_tokens is not None:
                    usage["input"] = suggestion.input_tokens
                if suggestion.output_tokens is not None:
                    usage["output"] = suggestion.output_tokens
                if usage:
                    update["usage_details"] = usage
                cost_details: dict[str, float] = {}
                if suggestion.cost_usd is not None:
                    cost_details["total"] = suggestion.cost_usd
                elif suggestion.cost_gbp is not None:
                    # Langfuse cost widgets expect a total. The unit is recorded in metadata.
                    cost_details["total"] = suggestion.cost_gbp
                if cost_details:
                    update["cost_details"] = cost_details
                metadata = {
                    "prompt_name": prompt.name,
                    "prompt_version": prompt.version,
                    "prompt_label": prompt.label,
                    "used_fallback_prompt": prompt.used_fallback,
                    "labelled_offline": suggestion.labelled_offline,
                    "model_id": suggestion.model_id,
                    "model_version": suggestion.model_id,
                }
                if settings.azure_openai_deployment:
                    metadata["azure_openai_deployment"] = settings.azure_openai_deployment
                if suggestion.cost_gbp is not None:
                    metadata["cost_gbp"] = suggestion.cost_gbp
                if suggestion.cost_label is not None:
                    metadata["cost_label"] = suggestion.cost_label
                metadata["mask_before_model"] = settings.mask_before_model
                update["metadata"] = metadata
                if suggestion.error:
                    update["level"] = "ERROR"
                    update["status_message"] = mask_known_values(suggestion.error, raw_invoice)
                generation.update(**update)
                generation_id = generation.id

            second_suggestion: ModelSuggestion | None = None
            if settings.self_consistency_enabled:
                with tracer.observation(
                    "cost_code.suggest_repeat",
                    as_type="generation",
                    input={"prompt": trace_prompt, "prompt_label": prompt.label},
                    metadata={
                        "prompt_name": prompt.name,
                        "prompt_version": prompt.version,
                        "prompt_label": prompt.label,
                        "self_consistency": True,
                        "model_id": suggestion.model_id,
                        "model_version": suggestion.model_id,
                    },
                ) as repeat:
                    second_suggestion = suggest_cost_code(
                        invoice,
                        hits,
                        settings=settings,
                        prompt_text=compiled,
                        prompt_name=prompt.name,
                        prompt_version=prompt.version,
                        prompt_label=prompt.label,
                        used_fallback_prompt=prompt.used_fallback,
                    )
                    repeat.update(
                        output=mask_with_payload(second_suggestion.model_dump(), raw_invoice),
                        model=second_suggestion.model_id,
                        metadata={
                            "prompt_name": prompt.name,
                            "prompt_version": prompt.version,
                            "prompt_label": prompt.label,
                            "self_consistency": True,
                            "model_id": second_suggestion.model_id,
                            "model_version": second_suggestion.model_id,
                        },
                    )
                    if second_suggestion.error:
                        repeat.update(
                            level="ERROR",
                            status_message=mask_known_values(second_suggestion.error, raw_invoice),
                        )

            with tracer.observation(
                "invoice.totals",
                as_type="tool",
                input={
                    "net_amount": invoice.net_amount,
                    "vat_amount": invoice.vat_amount,
                    "gross_amount": invoice.gross_amount,
                },
            ) as totals_obs:
                totals_delta = (invoice.net_amount + invoice.vat_amount) - invoice.gross_amount
                totals_ok = abs(totals_delta) < 0.02
                totals_obs.update(output={"totals_ok": totals_ok})

            with tracer.observation(
                "policy.checks",
                as_type="guardrail",
                input={"cost_code": suggestion.cost_code, "confidence": suggestion.confidence},
            ) as checks_obs:
                rules = run_rules(
                    invoice,
                    hits,
                    suggestion,
                    settings=settings,
                    second_suggestion=second_suggestion,
                )
                decision, reasons = decide(rules)
                basis = approval_basis(decision, reasons)
                checks_obs.update(
                    output={
                        "decision": decision,
                        "failed_rules": reasons,
                        "approval_basis": basis,
                        "rules": [rule.model_dump() for rule in rules],
                    }
                )
                _flag_failed_checks(checks_obs, reasons, basis)

            result = WorkflowResult(
                invoice_id=invoice.invoice_id,
                decision=decision,
                cost_code=suggestion.cost_code,
                reasons=reasons,
                retrieved_policy_ids=[hit.policy_id for hit in hits],
                suggestion=suggestion,
                rules=rules,
                trace_id=root.trace_id,
                review_required=decision == "review",
                metadata={
                    "processed_at": datetime.now(UTC).isoformat(),
                    "labelled_offline": suggestion.labelled_offline,
                    "approval_basis": basis,
                },
            )
            root.update(output=mask_with_payload(result.model_dump(mode="json"), raw_invoice))
            if decision == "review":
                _flag_root_review(root, reasons, basis)
            retrieval_relevant = any(
                rule.rule_id == "retrieval_relevant" and rule.passed for rule in rules
            )
            _record_run_scores(
                tracer,
                trace_id=root.trace_id,
                observation_id=generation_id,
                retrieval_top_score=top_retrieval_score(hits),
                retrieval_relevant=retrieval_relevant,
                policy_checks_passed=not reasons,
                model_confidence=suggestion.confidence,
                decision=decision,
                approval_basis_value=basis,
            )

    if result.review_required:
        enqueue_review(result, invoice, settings=settings, tracer=tracer)

    latency_ms = (time.perf_counter() - started) * 1000
    log_request(
        event=INVOICE_ROOT_OBSERVATION,
        request_id=request_id,
        latency_ms=round(latency_ms, 3),
        cost_usd=suggestion.cost_usd,
        cost_gbp=suggestion.cost_gbp,
        decision=result.decision,
        model=suggestion.model_id,
    )
    tracer.flush()
    return result
