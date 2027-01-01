#!/usr/bin/env python3
"""Upload the labelled synthetic dataset to the dedicated Langfuse project."""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

from app.datasets import DEFAULT_SUBSET_SEED, Split, stratified_limit
from app.domains.protocol import load_adapter
from app.langfuse_project import require_intended_project
from app.settings import Settings, clear_settings_cache
from app.tracing import get_tracer
from app.tracing.masking import mask_value


def _already_exists(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "already exists" in text or "conflict" in text or "409" in text


def upload_dataset(
    client: Any,
    *,
    split: Split,
    limit: int | None = None,
    seed: int = DEFAULT_SUBSET_SEED,
    case_ids: list[str] | None = None,
) -> dict[str, Any]:
    adapter = load_adapter()
    dataset_name = adapter.dataset_name()
    try:
        client.create_dataset(
            name=dataset_name,
            description="Synthetic labelled cases with known answers. Not client gold.",
            metadata={"licence": "CC0-1.0", "source": "synthetic", "split": split},
        )
        created = True
    except Exception as exc:
        if not _already_exists(exc):
            raise RuntimeError(f"Langfuse dataset creation failed: {exc}") from exc
        created = False
    cases = adapter.load_cases(split)
    if case_ids is not None:
        wanted = set(case_ids)
        cases = [case for case in cases if case["id"] in wanted]
        missing = sorted(wanted - {case["id"] for case in cases})
        if missing:
            raise RuntimeError(f"dataset split {split} is missing cases: {missing[:8]}")
    elif limit is not None:
        cases = stratified_limit(cases, limit, seed=seed)
    uploaded = 0
    for case in cases:
        try:
            client.create_dataset_item(
                dataset_name=dataset_name,
                id=case["id"],
                input=mask_value(case["input"]),
                expected_output=case["expected"],
                metadata={"tags": case["tags"], "licence": case["licence"], "split": split},
            )
        except Exception as exc:
            raise RuntimeError(f"Langfuse dataset item {case['id']} upload failed: {exc}") from exc
        uploaded += 1
    return {
        "dataset": dataset_name,
        "split": split,
        "created": created,
        "uploaded": uploaded,
        "limit": limit,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload labelled cases to Langfuse")
    parser.add_argument("--split", choices=["holdout", "dev"], default="holdout")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--seed", type=int, default=DEFAULT_SUBSET_SEED)
    args = parser.parse_args(argv)
    os.environ.setdefault("APP_ENV", "local")
    clear_settings_cache()
    settings = Settings(_env_file=None)
    tracer = get_tracer(settings)
    client = tracer.client
    if client is None:
        raise SystemExit("Langfuse is not configured")
    require_intended_project(settings)
    split: Split = "dev" if args.split == "dev" else "holdout"
    report = upload_dataset(client, split=split, limit=args.limit, seed=args.seed)
    print(json.dumps(report, indent=2))
    tracer.flush()
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))
