import pytest

from app.settings import Settings
from app.tracing import get_tracer


def test_tracing_noop_without_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    settings = Settings(_env_file=None, app_env="local")
    tracer = get_tracer(settings)
    assert tracer.enabled is False
    from app.tracing.client import TraceContext

    context = TraceContext(
        request_id="r1",
        user_id="u1",
        session_id="s1",
        document_type="invoice",
        environment="local",
        release="0.2.0",
    )
    with tracer.start_trace("invoice.process", context, invoice={"id": "INV-1"}):
        with tracer.observation("policy.retrieve", as_type="retriever"):
            pass
