"""Fail-safe Langfuse tracing, separated from any sample workflow.

Langfuse being down, unconfigured, or missing the optional package must never
break the application. All export paths catch and log errors.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from app.settings import Settings
from app.tracing.masking import mask_exception, mask_otel_attribute, mask_value

LOGGER = logging.getLogger("app.tracing")

ObservationType = Literal[
    "span",
    "generation",
    "retriever",
    "tool",
    "guardrail",
    "evaluator",
    "chain",
    "agent",
]


@dataclass
class TraceContext:
    """Identifiers and labels attached to one request trace."""

    request_id: str
    user_id: str
    session_id: str
    document_type: str
    environment: str
    release: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ObservationHandle:
    """Safe wrapper around a Langfuse observation or a no-op stand-in."""

    def __init__(self, inner: Any | None = None) -> None:
        self._inner = inner
        self.trace_id: str | None = getattr(inner, "trace_id", None) if inner else None
        self.id: str | None = getattr(inner, "id", None) if inner else None

    def update(self, **kwargs: Any) -> None:
        if self._inner is None:
            return
        safe = {key: mask_value(value) for key, value in kwargs.items()}
        try:
            self._inner.update(**safe)
        except Exception:
            LOGGER.warning("Langfuse observation update failed; continuing")

    def record_error(self, exc: BaseException) -> None:
        self.update(level="ERROR", status_message=mask_exception(exc))


class Tracer:
    """Application tracer. `enabled` is false when Langfuse is unavailable."""

    enabled: bool = False

    def start_trace(self, name: str, context: TraceContext, **input_data: Any) -> Any:
        raise NotImplementedError

    def observation(
        self,
        name: str,
        *,
        as_type: ObservationType = "span",
        **kwargs: Any,
    ) -> Any:
        raise NotImplementedError

    def flush(self) -> None:
        return None

    def score(self, **kwargs: Any) -> None:
        return None

    @contextmanager
    def prompt_attributes(self, *, tags: list[str]) -> Iterator[None]:
        """Attach prompt tags to the current trace. No-op when tracing is off."""
        del tags
        yield

    @property
    def client(self) -> Any | None:
        return None


class NoOpTracer(Tracer):
    """Used when Langfuse keys are absent or the client cannot start."""

    enabled = False

    @contextmanager
    def start_trace(
        self, name: str, context: TraceContext, **input_data: Any
    ) -> Iterator[ObservationHandle]:
        yield ObservationHandle()

    @contextmanager
    def observation(
        self,
        name: str,
        *,
        as_type: ObservationType = "span",
        **kwargs: Any,
    ) -> Iterator[ObservationHandle]:
        yield ObservationHandle()


def _mask_otel_spans(*, params: Any) -> Any:
    """Export-stage masking hook for Langfuse Python SDK v5."""
    try:
        from langfuse.types import MaskOtelSpansResult, OtelSpanPatch
    except Exception:
        return None
    patches: dict[Any, Any] = {}
    try:
        for identifier, span in params.spans.items():
            replacements: dict[str, Any] = {}
            for key, value in span.attributes.items():
                masked = mask_otel_attribute(str(key), value)
                if masked != value:
                    replacements[str(key)] = masked
            if replacements:
                patches[identifier] = OtelSpanPatch(set_attributes=replacements)
    except Exception:
        LOGGER.warning("Langfuse export masking failed; dropping this export batch")
        raise
    return MaskOtelSpansResult(span_patches=patches)


class LangfuseTracer(Tracer):
    """Langfuse-backed tracer with masking and fail-safe export."""

    enabled = True

    def __init__(self, client: Any, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    @property
    def client(self) -> Any:
        return self._client

    @contextmanager
    def start_trace(
        self, name: str, context: TraceContext, **input_data: Any
    ) -> Iterator[ObservationHandle]:
        masked_input = mask_value(input_data)
        metadata = mask_value(
            {
                "document_type": context.document_type,
                "release": context.release,
                "request_id": context.request_id,
                **context.metadata,
            }
        )
        try:
            from langfuse import propagate_attributes
        except Exception:
            propagate_attributes = None  # type: ignore[assignment]

        observation_cm = None
        handle = ObservationHandle()
        try:
            observation_cm = self._client.start_as_current_observation(
                as_type="span",
                name=name,
                input=masked_input,
                metadata=metadata,
                version=context.release,
            )
            inner = observation_cm.__enter__()
            handle = ObservationHandle(inner)
        except Exception:
            LOGGER.warning("Langfuse trace start failed; continuing without export")
            yield ObservationHandle()
            return

        propagate_cm = None
        try:
            if propagate_attributes is not None:
                propagate_cm = propagate_attributes(
                    user_id=context.user_id,
                    session_id=context.session_id,
                    metadata=metadata,
                    version=context.release,
                    tags=[context.document_type, context.environment],
                    environment=context.environment,
                )
                propagate_cm.__enter__()
            yield handle
        except Exception as exc:
            handle.record_error(exc)
            raise
        finally:
            if propagate_cm is not None:
                try:
                    propagate_cm.__exit__(None, None, None)
                except Exception:
                    LOGGER.warning("Langfuse attribute propagation failed")
            if observation_cm is not None:
                try:
                    observation_cm.__exit__(None, None, None)
                except Exception:
                    LOGGER.warning("Langfuse trace close failed")

    @contextmanager
    def observation(
        self,
        name: str,
        *,
        as_type: ObservationType = "span",
        **kwargs: Any,
    ) -> Iterator[ObservationHandle]:
        safe_kwargs = {key: mask_value(value) for key, value in kwargs.items()}
        observation_cm = None
        handle = ObservationHandle()
        started = datetime.now(UTC)
        try:
            observation_cm = self._client.start_as_current_observation(
                as_type=as_type,
                name=name,
                **safe_kwargs,
            )
            inner = observation_cm.__enter__()
            handle = ObservationHandle(inner)
        except Exception:
            LOGGER.warning("Langfuse observation start failed; continuing")
            yield ObservationHandle()
            return
        try:
            yield handle
        except Exception as exc:
            handle.record_error(exc)
            raise
        finally:
            elapsed_ms = (datetime.now(UTC) - started).total_seconds() * 1000
            handle.update(metadata={"duration_ms": round(elapsed_ms, 3)})
            if observation_cm is not None:
                try:
                    observation_cm.__exit__(None, None, None)
                except Exception:
                    LOGGER.warning("Langfuse observation close failed")

    def flush(self) -> None:
        try:
            self._client.flush()
        except Exception:
            LOGGER.warning("Langfuse flush failed; continuing")

    def score(self, **kwargs: Any) -> None:
        try:
            self._client.create_score(**kwargs)
        except Exception:
            LOGGER.warning("Langfuse score export failed; continuing")

    @contextmanager
    def prompt_attributes(self, *, tags: list[str]) -> Iterator[None]:
        """Propagate prompt version and label tags onto the current trace."""
        try:
            from langfuse import propagate_attributes
        except Exception:
            yield
            return
        manager = None
        try:
            manager = propagate_attributes(tags=tags)
            manager.__enter__()
        except Exception:
            LOGGER.warning("Langfuse prompt tag propagation failed; continuing")
            manager = None
        try:
            yield
        finally:
            if manager is not None:
                try:
                    manager.__exit__(None, None, None)
                except Exception:
                    LOGGER.warning("Langfuse prompt tag propagation failed; continuing")


def _host(settings: Settings) -> str | None:
    return settings.langfuse_base_url or settings.langfuse_host


def get_tracer(settings: Settings | None = None) -> Tracer:
    """Return a Langfuse tracer, or a no-op if keys are missing or setup fails."""
    if settings is None:
        return NoOpTracer()
    public = settings.langfuse_public_key
    secret = settings.langfuse_secret_key
    if public is None or secret is None:
        return NoOpTracer()
    public_value = public.get_secret_value()
    secret_value = secret.get_secret_value()
    if not public_value or not secret_value:
        return NoOpTracer()
    try:
        from langfuse import Langfuse
    except ImportError:
        LOGGER.info("Langfuse package not installed; tracing disabled")
        return NoOpTracer()

    kwargs: dict[str, Any] = {
        "public_key": public_value,
        "secret_key": secret_value,
        "mask_otel_spans": _mask_otel_spans,
    }
    host = _host(settings)
    if host:
        kwargs["base_url"] = host
    if settings.app_release:
        kwargs["release"] = settings.app_release
    kwargs["environment"] = settings.app_env
    # Ensure SDK env vars match settings when callers rely on get_client().
    os.environ.setdefault("LANGFUSE_PUBLIC_KEY", public_value)
    os.environ.setdefault("LANGFUSE_SECRET_KEY", secret_value)
    if host:
        os.environ.setdefault("LANGFUSE_BASE_URL", host)
    try:
        client = Langfuse(**kwargs)
    except Exception:
        LOGGER.warning("Langfuse client failed to start; tracing disabled")
        return NoOpTracer()
    LOGGER.info("Langfuse tracing enabled")
    return LangfuseTracer(client, settings)


def public_trace_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Return a masked copy suitable for logs or local artefacts."""
    masked = mask_value(dict(payload))
    if not isinstance(masked, dict):
        return {"value": masked}
    loaded = json.loads(json.dumps(masked, default=str))
    if not isinstance(loaded, dict):
        return {"value": loaded}
    return loaded
