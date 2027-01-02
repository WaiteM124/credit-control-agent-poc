"""Load development or holdout cases. Tuning commands must not read the holdout."""

from __future__ import annotations

import json
import os
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Literal

from app.domain_config import load_domain

Split = Literal["dev", "holdout", "generalisation"]
FORBID_HOLDOUT_ENV = "AP_EVAL_FORBID_HOLDOUT"
DEFAULT_SUBSET_SEED = 0


def holdout_forbidden() -> bool:
    return os.environ.get(FORBID_HOLDOUT_ENV, "").strip() == "1"


def load_cases(split: Split, directory: Path | None = None) -> list[dict[str, Any]]:
    """Load one split. Holdout reads fail when AP_EVAL_FORBID_HOLDOUT=1."""
    if split == "holdout" and holdout_forbidden():
        raise RuntimeError(
            "holdout cases are locked. Unset AP_EVAL_FORBID_HOLDOUT to run the gate."
        )
    root = directory or load_domain().dataset_path()
    split_dir = root / split
    cases: list[dict[str, Any]] = []
    paths = sorted(split_dir.glob("*.jsonl"))
    if not paths:
        raise FileNotFoundError(f"no JSONL datasets in {split_dir}")
    for path in paths:
        for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            line = raw.strip()
            if not line:
                continue
            item = json.loads(line)
            missing = {"id", "input", "expected", "tags", "source", "licence"} - set(item)
            if missing:
                raise ValueError(f"{path.name}:{line_no} missing fields {sorted(missing)}")
            cases.append(item)
    if not cases:
        raise ValueError(f"no eval cases in {split_dir}")
    return cases


def forbid_holdout() -> None:
    """Mark the process as a tuning or inspection command."""
    os.environ[FORBID_HOLDOUT_ENV] = "1"


def stratified_holdout_ids(cases: list[dict[str, Any]]) -> set[str]:
    """Holdout ids: within each expected decision/action, sort by id, keep index % 3 == 0."""
    by_decision: dict[str, list[str]] = {}
    for case in cases:
        expected = case.get("expected", {})
        # Support both invoice domain (decision) and credit control (next_action)
        decision = str(expected.get("decision") or expected.get("next_action") or "unknown")
        by_decision.setdefault(decision, []).append(str(case["id"]))
    holdout: set[str] = set()
    for ids in by_decision.values():
        for index, case_id in enumerate(sorted(ids)):
            if index % 3 == 0:
                holdout.add(case_id)
    return holdout


def _case_tags(case: dict[str, Any]) -> set[str]:
    raw = case.get("tags") or []
    if not isinstance(raw, list):
        return set()
    return {str(tag) for tag in raw}


def configured_edge_tags() -> tuple[str, ...]:
    return tuple(load_domain().edge_tags)


def subset_composition(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Count decision, other expected labels and configured edge tags."""
    decisions: Counter[str] = Counter()
    expected_fields: dict[str, Counter[str]] = defaultdict(Counter)
    edge_tags: Counter[str] = Counter()
    tags = configured_edge_tags()
    for case in cases:
        expected = case.get("expected") or {}
        if not isinstance(expected, dict):
            expected = {}
        decisions[str(expected.get("decision"))] += 1
        for field, value in expected.items():
            if field == "decision":
                continue
            if isinstance(value, (str, int, float, bool)) or value is None:
                expected_fields[str(field)][str(value)] += 1
        case_tags = _case_tags(case)
        for tag in tags:
            if tag in case_tags:
                edge_tags[tag] += 1
    composition: dict[str, Any] = {
        "n": len(cases),
        "decision": dict(sorted(decisions.items())),
        "edge_tags": {tag: int(edge_tags.get(tag, 0)) for tag in tags},
    }
    for field, counts in sorted(expected_fields.items()):
        composition[field] = dict(sorted(counts.items()))
    return composition


def stratified_limit(
    cases: list[dict[str, Any]],
    limit: int,
    *,
    seed: int = DEFAULT_SUBSET_SEED,
) -> list[dict[str, Any]]:
    """Return a seeded subset of ``limit`` cases.

    The draw first keeps a minimum of each available configured edge tag, then
    fills the rest by expected decision and other scalar expected fields. The
    seed makes the draw repeatable. Cases are returned sorted by id.
    """
    if limit <= 0:
        raise ValueError("limit must be positive")
    if limit >= len(cases):
        return list(cases)
    rng = random.Random(seed)
    chosen: dict[str, dict[str, Any]] = {}

    def _take(case: dict[str, Any]) -> None:
        chosen[str(case["id"])] = case

    n_cases = len(cases)
    edge_tags = configured_edge_tags()
    tags_by_rarity = sorted(
        edge_tags,
        key=lambda tag: sum(1 for case in cases if tag in _case_tags(case)),
    )
    for tag in tags_by_rarity:
        tagged = [case for case in cases if tag in _case_tags(case)]
        if not tagged:
            continue
        already = sum(1 for case in chosen.values() if tag in _case_tags(case))
        target = min(len(tagged), max(1, round(limit * (len(tagged) / n_cases))))
        need = max(0, target - already)
        pool = [case for case in tagged if str(case["id"]) not in chosen]
        rng.shuffle(pool)
        for case in pool:
            if need <= 0 or len(chosen) >= limit:
                break
            _take(case)
            need -= 1

    remaining = [case for case in cases if str(case["id"]) not in chosen]
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for case in remaining:
        expected = case.get("expected") or {}
        if not isinstance(expected, dict):
            expected = {}
        keys = ["decision"]
        extra = sorted(
            field
            for field, value in expected.items()
            if field != "decision" and isinstance(value, (str, int, float, bool))
        )
        keys.extend(extra)
        key = tuple(str(expected.get(field)) for field in keys)
        groups[key].append(case)
    group_keys = sorted(groups)
    for key in group_keys:
        rng.shuffle(groups[key])
    while len(chosen) < limit:
        progressed = False
        for key in group_keys:
            if len(chosen) >= limit:
                break
            if groups[key]:
                _take(groups[key].pop())
                progressed = True
        if not progressed:
            break
    return [chosen[case_id] for case_id in sorted(chosen)]


def write_split(
    cases: list[dict[str, Any]],
    *,
    directory: Path,
    stem: str,
) -> dict[str, Path]:
    """Write stratified development and holdout JSONL files."""
    holdout_ids = stratified_holdout_ids(cases)
    written: dict[str, Path] = {}
    for split, selected in (
        ("holdout", [case for case in cases if str(case["id"]) in holdout_ids]),
        ("dev", [case for case in cases if str(case["id"]) not in holdout_ids]),
    ):
        path = directory / split / f"{stem}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(case, ensure_ascii=True) for case in selected]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        written[split] = path
    return written
