"""Structured JSON logging, optional tracing, and a cost-per-request convention.

Cost convention
---------------
Request logs and traces use the field name `cost_usd` for a measured cost in
US dollars. Only include it when the caller actually measured a value. Never
invent or estimate a cost to fill the field.

When a sterling figure is also known from a sourced conversion, log `cost_gbp`
alongside `cost_usd`. Do not invent either value.

Langfuse
--------
`get_tracer` returns a no-op tracer when Langfuse keys are absent, the
`langfuse` package is not installed, or the client fails to start.
Key values are never logged. Tracing lives in `app.tracing` so sample
applications can reuse it without importing workflow code.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from app.settings import Settings
from app.tracing import get_tracer as get_kit_tracer
from app.tracing.masking import mask_text

_COST_FIELD = "cost_usd"
_CONFIGURED = False
_SECRET_VALUES: list[str] = []

LOGGER = logging.getLogger("app")


def _redact(text: str) -> str:
    redacted = mask_text(text)
    for secret in _SECRET_VALUES:
        if secret:
            redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


class JsonFormatter(logging.Formatter):
    """One JSON object per log line."""

    reserved = ("request_id", "event", "latency_ms", _COST_FIELD, "cost_gbp")

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact(record.getMessage()),
        }
        for key in self.reserved:
            if hasattr(record, key):
                value = getattr(record, key)
                if key in {_COST_FIELD, "cost_gbp"} and value is None:
                    continue
                payload[key] = value if not isinstance(value, str) else _redact(value)
        if record.exc_info:
            payload["exception"] = _redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", *, settings: Settings | None = None) -> None:
    """Idempotent JSON logging to stderr. Optional `settings` enable secret redaction."""
    global _CONFIGURED, _SECRET_VALUES
    if settings is not None:
        _SECRET_VALUES = settings.secret_values()
    if _CONFIGURED:
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    _CONFIGURED = True


def log_request(
    *,
    event: str,
    request_id: str,
    latency_ms: float,
    cost_usd: float | None = None,
    cost_gbp: float | None = None,
    **extra: Any,
) -> None:
    """Log one request. Pass cost fields only when they were measured."""
    payload: dict[str, Any] = {
        "event": event,
        "request_id": request_id,
        "latency_ms": latency_ms,
    }
    if cost_usd is not None:
        payload[_COST_FIELD] = cost_usd
    if cost_gbp is not None:
        payload["cost_gbp"] = cost_gbp
    payload.update(extra)
    LOGGER.info("request %s", event, extra=payload)


class NoOpTracer:
    """Compatibility wrapper used by older call sites and tests."""

    enabled: bool = False

    @contextmanager
    def span(self, name: str, **_attributes: Any) -> Iterator[None]:
        yield None


class LangfuseTracer:
    """Compatibility wrapper around the kit tracer."""

    enabled: bool = True

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[Any]:
        with self._inner.observation(name, as_type="span", metadata=attributes) as handle:
            yield handle


def get_tracer(settings: Settings | None = None) -> NoOpTracer | LangfuseTracer:
    """Return a Langfuse tracer, or a no-op if keys are missing or setup fails."""
    tracer = get_kit_tracer(settings)
    if not tracer.enabled:
        return NoOpTracer()
    return LangfuseTracer(tracer)
