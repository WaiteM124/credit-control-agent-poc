from __future__ import annotations

from pathlib import Path

import pytest

from app.domains.protocol import load_adapter
from app.new_poc import scaffold
from app.settings import Settings
from app.tracing import NoOpTracer


def test_invoice_adapter_declares_example_names() -> None:
    adapter = load_adapter()
    assert adapter.prompt_name() == "invoice_cost_code"
    assert adapter.dataset_name() == "invoice-cost-code-synthetic"
    assert adapter.metric_names() == ("cost_code_exact", "decision_exact", "retrieval_exact")
    assert adapter.observation_names() == ("invoice.process", "cost_code.suggest")
    cases = adapter.load_cases("holdout")
    assert cases
    predicted = adapter.run_case(
        cases[0],
        settings=Settings(_env_file=None, app_env="local", llm_provider="offline"),
        tracer=NoOpTracer(),
    )
    assert "decision" in predicted
    assert "cost_code" in predicted
    assert predicted.get("model_id") == "offline-deterministic-invoice-coder"


def test_new_poc_scaffold_does_not_copy_invoice_checks(tmp_path: Path) -> None:
    written = scaffold("claims", root=tmp_path)
    texts = "\n".join(path.read_text(encoding="utf-8") for path in written if path.is_file())
    assert "AUTO_APPROVE_LIMIT_GBP" not in texts
    assert "invoice_totals" not in texts
    assert "cost_code_exact" not in texts
    assert (tmp_path / "evals" / "datasets" / "claims" / "dev" / "claims_cases.jsonl").is_file()
    assert (tmp_path / "evals" / "datasets" / "claims" / "holdout" / "claims_cases.jsonl").is_file()
    adapter = (tmp_path / "src" / "app" / "domains" / "claims" / "adapter.py").read_text(
        encoding="utf-8"
    )
    assert "NotImplementedError" in adapter
    assert "process_invoice" not in adapter


def test_new_poc_rejects_invoice_name() -> None:
    with pytest.raises(SystemExit, match="already present"):
        scaffold("invoice")
