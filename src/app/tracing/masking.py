"""Redact personal and bank details before telemetry leaves the process.

Masking is applied to inputs, outputs, metadata and exception text. It is a
best-effort control, not a guarantee. See docs/masking.md for limits.
"""

from __future__ import annotations

import json
import re
from typing import Any

REDACTED = "[REDACTED]"

# Field names whose values are treated as sensitive even without a matching pattern.
_SENSITIVE_KEYS = frozenset(
    {
        "account_holder",
        "account_name",
        "account_number",
        "address",
        "bank_account",
        "billing_address",
        "contact_name",
        "email",
        "iban",
        "name",
        "payee_name",
        "phone",
        "sort_code",
        "supplier_address",
        "supplier_email",
        "supplier_name",
        "supplier_phone",
        "vat_number",
    }
)

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE = re.compile(
    r"(?<!\w)(?:\+44\s?\d{2,4}|\(?0\d{2,4}\)?)"
    r"[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w)"
)
_SORT_CODE = re.compile(r"\b\d{2}-\d{2}-\d{2}\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_VAT = re.compile(r"\bGB\d{9}(?:\d{3})?\b|\bGB\d{3}\s?\d{4}\s?\d{2}(?:\s?\d{3})?\b")
_UK_POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.IGNORECASE)
# Eight-digit UK account numbers. Applied after sort codes and IBANs.
_ACCOUNT_NUMBER = re.compile(r"\b\d{8}\b")
# Titled names such as "Ms A. Example". Bare personal names are not reliably detected.
_TITLED_NAME = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b")


def mask_text(text: str) -> str:
    """Return `text` with known sensitive patterns replaced."""
    masked = _EMAIL.sub(f"{REDACTED}_EMAIL", text)
    masked = _IBAN.sub(f"{REDACTED}_IBAN", masked)
    masked = _SORT_CODE.sub(f"{REDACTED}_SORT_CODE", masked)
    masked = _VAT.sub(f"{REDACTED}_VAT", masked)
    masked = _PHONE.sub(f"{REDACTED}_PHONE", masked)
    masked = _UK_POSTCODE.sub(f"{REDACTED}_POSTCODE", masked)
    masked = _TITLED_NAME.sub(f"{REDACTED}_NAME", masked)
    masked = _ACCOUNT_NUMBER.sub(f"{REDACTED}_ACCOUNT", masked)
    return masked


def mask_known_values(text: str, payload: dict[str, Any]) -> str:
    """Redact known sensitive field values, then apply pattern masking.

    Prompt text stores invoice JSON as a string, so field-name masking alone
    cannot see keys such as `supplier_name`. Replace those values first.
    """
    masked = text
    replacements: list[tuple[str, str]] = []
    for key, value in payload.items():
        if key.lower() not in _SENSITIVE_KEYS or not isinstance(value, str) or not value:
            continue
        replacements.append((value, f"{REDACTED}_{key.upper()}"))
    for value, replacement in sorted(replacements, key=lambda item: len(item[0]), reverse=True):
        masked = masked.replace(value, replacement)
    return mask_text(masked)


def mask_with_payload(value: Any, payload: dict[str, Any]) -> Any:
    """Recursively mask a value, including known field values inside strings."""
    if isinstance(value, str):
        return mask_known_values(value, payload)
    if isinstance(value, dict):
        return {str(k): mask_with_payload(v, payload) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_with_payload(item, payload) for item in value]
    return mask_value(value)


def mask_value(value: Any, *, key: str | None = None) -> Any:
    """Recursively mask strings, mappings and sequences."""
    if key is not None and key.lower() in _SENSITIVE_KEYS:
        if value is None:
            return None
        return f"{REDACTED}_{key.upper()}"
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {str(k): mask_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_value(item) for item in value]
    if isinstance(value, tuple):
        return [mask_value(item) for item in value]
    return value


def mask_exception(exc: BaseException) -> str:
    """Mask exception text before it is logged or exported."""
    return mask_text(f"{type(exc).__name__}: {exc}")


def mask_json_attribute(raw: str) -> str:
    """Mask a JSON-encoded OpenTelemetry attribute, preserving JSON encoding."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return mask_text(raw)
    return json.dumps(mask_value(parsed), default=str)


def mask_otel_attribute(key: str, value: Any) -> Any:
    """Mask one OpenTelemetry attribute value."""
    if not isinstance(value, str):
        return value
    metadata_prefixes = (
        "langfuse.observation.metadata.",
        "langfuse.trace.metadata.",
        "langfuse.observation.input",
        "langfuse.observation.output",
        "langfuse.trace.input",
        "langfuse.trace.output",
    )
    if key.startswith(metadata_prefixes) or key in {
        "langfuse.observation.input",
        "langfuse.observation.output",
        "langfuse.trace.input",
        "langfuse.trace.output",
        "input",
        "output",
    }:
        return mask_json_attribute(value)
    return mask_text(value)
