"""Record masked observations so a saved eval report can republish traces."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from app.tracing.client import ObservationHandle, ObservationType, TraceContext, Tracer
from app.tracing.masking import mask_value

_OBSERVATION_TYPES: frozenset[str] = frozenset(
    {
        "span",
        "generation",
        "retriever",
        "tool",
        "guardrail",
        "evaluator",
        "chain",
        "agent",
    }
)


class _RecordingInner:
    def __init__(self, node: dict[str, Any], trace_id: str) -> None:
        self._node = node
        self.trace_id = trace_id
        self.id = str(node["name"])

    def update(self, **kwargs: Any) -> None:
        self._node.setdefault("updates", []).append(dict(kwargs))


class RecordingTracer(Tracer):
    """Capture one case trace without sending it to Langfuse."""

    enabled = True

    def __init__(self) -> None:
        self._trace_id = "recorded-trace"
        self.root: dict[str, Any] | None = None
        self.scores: list[dict[str, Any]] = []
        self.prompt_tags: list[str] = []
        self._stack: list[dict[str, Any]] = []

    def snapshot(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "scores": list(self.scores),
            "prompt_tags": list(self.prompt_tags),
        }

    @contextmanager
    def start_trace(
        self, name: str, context: TraceContext, **input_data: Any
    ) -> Iterator[ObservationHandle]:
        node: dict[str, Any] = {
            "name": name,
            "as_type": "span",
            "input": mask_value(input_data),
            "metadata": mask_value(
                {
                    "document_type": context.document_type,
                    "release": context.release,
                    "request_id": context.request_id,
                    **context.metadata,
                }
            ),
            "updates": [],
            "children": [],
        }
        self.root = node
        self._stack = [node]
        handle = ObservationHandle(_RecordingInner(node, self._trace_id))
        try:
            yield handle
        except Exception as exc:
            handle.record_error(exc)
            raise
        finally:
            self._stack = []

    @contextmanager
    def observation(
        self,
        name: str,
        *,
        as_type: ObservationType = "span",
        **kwargs: Any,
    ) -> Iterator[ObservationHandle]:
        node: dict[str, Any] = {
            "name": name,
            "as_type": as_type,
            "input": mask_value(kwargs.get("input")),
            "metadata": mask_value(kwargs.get("metadata")),
            "updates": [],
            "children": [],
        }
        if self._stack:
            self._stack[-1].setdefault("children", []).append(node)
        elif self.root is None:
            self.root = node
        self._stack.append(node)
        handle = ObservationHandle(_RecordingInner(node, self._trace_id))
        try:
            yield handle
        except Exception as exc:
            handle.record_error(exc)
            raise
        finally:
            if self._stack and self._stack[-1] is node:
                self._stack.pop()

    def score(self, **kwargs: Any) -> None:
        self.scores.append({key: mask_value(value) for key, value in kwargs.items()})

    @contextmanager
    def prompt_attributes(self, *, tags: list[str]) -> Iterator[None]:
        self.prompt_tags = list(tags)
        yield


def replay_trace(tracer: Tracer, snapshot: dict[str, Any]) -> None:
    """Rebuild recorded observations on a live tracer. Does not call the model."""
    root = snapshot.get("root")
    if not isinstance(root, dict):
        return
    tags = snapshot.get("prompt_tags") or []
    tag_list = [str(tag) for tag in tags] if isinstance(tags, list) else []
    with tracer.prompt_attributes(tags=tag_list):
        _replay_node(tracer, root, is_root=True)
        scores = snapshot.get("scores") or []
        if isinstance(scores, list):
            for score in scores:
                if isinstance(score, dict):
                    tracer.score(**score)


def _replay_node(tracer: Tracer, node: dict[str, Any], *, is_root: bool) -> None:
    name = str(node.get("name") or "observation")
    raw_input = node.get("input")
    input_data = raw_input if isinstance(raw_input, dict) else {"value": raw_input}
    if is_root:
        raw_metadata = node.get("metadata")
        metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
        context = TraceContext(
            request_id=str(metadata.get("request_id") or "replay"),
            user_id="eval_user",
            session_id="eval_session",
            document_type=str(metadata.get("document_type") or "case"),
            environment=str(metadata.get("environment") or "local"),
            release=str(metadata.get("release") or "replay"),
            metadata=metadata,
        )
        with tracer.start_trace(name, context, **input_data) as handle:
            _apply_updates(handle, node)
            for child in node.get("children") or []:
                if isinstance(child, dict):
                    _replay_node(tracer, child, is_root=False)
        return
    raw_type = str(node.get("as_type") or "span")
    as_type: ObservationType = (
        cast(ObservationType, raw_type) if raw_type in _OBSERVATION_TYPES else "span"
    )
    with tracer.observation(name, as_type=as_type, input=input_data) as handle:
        _apply_updates(handle, node)
        for child in node.get("children") or []:
            if isinstance(child, dict):
                _replay_node(tracer, child, is_root=False)


def _apply_updates(handle: ObservationHandle, node: dict[str, Any]) -> None:
    for update in node.get("updates") or []:
        if isinstance(update, dict):
            handle.update(**update)
