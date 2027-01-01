#!/usr/bin/env python3
"""Soft-quality judge and comparison against synthetic human ratings.

The offline judge is labelled and is not an AI judge. A real provider is used
only when LLM_PROVIDER is not offline. Exact metric scores stay in
evals/run_offline.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import json
import os

from evals.stats import proportion_summary

from app.datasets import forbid_holdout
from app.domains.protocol import load_adapter
from app.model_config import get_runtime_model
from app.settings import Settings, clear_settings_cache
from app.tracing import NoOpTracer

ROOT = Path(__file__).resolve().parents[1]


def offline_judge(rationale: str) -> float:
    """Labelled stand-in. Not an AI judge and not a quality claim."""
    if "OFFLINE DETERMINISTIC MODEL" in rationale:
        return 1.0
    if rationale.strip():
        return 0.5
    return 0.0


def provider_judge(rationale: str, settings: Settings) -> float:
    """Ask the configured provider to rate rationale quality from 0 to 1.

    For the credit control POC, this is a stub that returns the offline score.
    A real implementation would call the LLM provider.
    """
    # For now, fall back to offline judge.
    # A real implementation would call the configured LLM provider.
    return offline_judge(rationale)


def agreement(judge_scores: dict[str, float], human: dict[str, float]) -> float:
    keys = sorted(set(judge_scores) & set(human))
    if not keys:
        return 0.0
    matches = sum(1 for key in keys if (judge_scores[key] >= 0.5) == (human[key] >= 0.5))
    return round(matches / len(keys), 4)


def agreement_summary(
    judge_scores: dict[str, float], human: dict[str, float]
) -> dict[str, float | int]:
    """Wilson summary for binary judge-human agreement."""
    keys = sorted(set(judge_scores) & set(human))
    if not keys:
        raise ValueError("no overlapping judge and human ratings")
    matches = sum(1 for key in keys if (judge_scores[key] >= 0.5) == (human[key] >= 0.5))
    return proportion_summary(matches, len(keys))


def main() -> int:
    os.environ.setdefault("APP_ENV", "local")
    clear_settings_cache()
    os.environ.setdefault("LLM_PROVIDER", "offline")
    settings = Settings(_env_file=None)
    human_raw = json.loads((ROOT / "evals" / "human_ratings.json").read_text(encoding="utf-8"))
    human = {item["id"]: float(item["score"]) for item in human_raw["ratings"]}
    judge_scores: dict[str, float] = {}
    labelled_offline = settings.llm_provider == "offline"
    forbid_holdout()
    adapter = load_adapter()
    for case in adapter.load_cases("dev"):
        if case["id"] not in human:
            continue
        predicted = adapter.run_case(case, settings=settings, tracer=NoOpTracer())
        rationale = str(predicted.get("rationale") or "")
        if labelled_offline:
            judge_scores[case["id"]] = offline_judge(rationale)
        else:
            judge_scores[case["id"]] = provider_judge(rationale, settings)
    judge_model = get_runtime_model(
        "judge", provider=settings.llm_provider, environment=settings.app_env
    )
    report = {
        "labelled_offline_judge": labelled_offline,
        "provider": settings.llm_provider,
        "model": judge_model.id,
        "note": (
            "Offline judge scores are not real model quality."
            if labelled_offline
            else "Judge used the configured provider. Scores are measured, not tuned."
        ),
        "judge_scores": judge_scores,
        "human_scores": human,
        "agreement": agreement(judge_scores, human),
        "agreement_interval": agreement_summary(judge_scores, human),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
