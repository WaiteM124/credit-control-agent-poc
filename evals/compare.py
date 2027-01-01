#!/usr/bin/env python3
"""Run two prompt versions side by side on the invoice dataset.

The default provider is the labelled offline stand-in, which ignores prompt
wording. Set LLM_PROVIDER to a real provider to compare prompt versions.
The report includes cost code, decision, confidence and rationale so a real
model can show a difference even when the routing decision stays the same.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import json
import os

from evals.run_offline import proportions_from_rows, score

from app.datasets import forbid_holdout
from app.domain_config import load_domain
from app.domains.protocol import load_adapter
from app.prompts import load_prompt
from app.settings import Settings, clear_settings_cache
from app.tracing import NoOpTracer

ROOT = Path(__file__).resolve().parents[1]


def _run(version: int) -> dict[str, object]:
    os.environ.setdefault("APP_ENV", "local")
    os.environ.setdefault("LLM_PROVIDER", "offline")
    os.environ["RETRIEVAL_MODE"] = "normal"
    clear_settings_cache()
    settings = Settings(_env_file=None)
    forbid_holdout()
    adapter = load_adapter()
    prompt_text = load_prompt(adapter.prompt_name(), version)
    rows = []
    model_ids: set[str] = set()
    for case in adapter.load_cases("dev"):
        predicted = adapter.run_case(
            case,
            settings=settings,
            tracer=NoOpTracer(),
            prompt_version=version,
            session_id=f"compare_v{version}",
        )
        model_ids.add(str(predicted.get("model_id") or "none"))
        rows.append(
            {
                "id": case["id"],
                "expected": case["expected"],
                "predicted": predicted,
            }
        )
    named_models = sorted(model_id for model_id in model_ids if model_id != "none")
    model_label = ", ".join(named_models) if named_models else settings.llm_provider
    return {
        "prompt_version": version,
        "prompt_chars": len(prompt_text),
        "metrics": score(rows),
        "proportions": proportions_from_rows(rows),
        "cases": rows,
        "provider": settings.llm_provider,
        "model": model_label,
        "note": (
            "Compared with the labelled offline model. Not real model quality."
            if settings.llm_provider == "offline"
            else "Compared with the configured provider. Scores are measured, not tuned."
        ),
    }


def case_differences(left: dict[str, object], right: dict[str, object]) -> list[dict[str, object]]:
    """Return cases whose predicted coding fields differ between versions."""
    diffs: list[dict[str, object]] = []
    left_cases = left["cases"]
    right_cases = right["cases"]
    assert isinstance(left_cases, list)
    assert isinstance(right_cases, list)
    fields = (*load_domain().predicted_compare_fields(), "confidence", "rationale", "error")
    for first, second in zip(left_cases, right_cases, strict=True):
        changed = {
            field: {
                "v1": first["predicted"].get(field),
                "v2": second["predicted"].get(field),
            }
            for field in fields
            if first["predicted"].get(field) != second["predicted"].get(field)
        }
        if changed:
            diffs.append({"id": first["id"], "changed": changed})
    return diffs


def main() -> int:
    left = _run(1)
    right = _run(2)
    diffs = case_differences(left, right)
    report = {
        "left": left,
        "right": right,
        "differences": diffs,
        "n_differences": len(diffs),
    }
    out = ROOT / "evals" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    path = out / "compare.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
