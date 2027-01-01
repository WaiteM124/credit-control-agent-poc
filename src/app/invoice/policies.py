"""Load synthetic policy documents from data/policies/."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from app.invoice.models import Policy
from app.paths import repo_root


def load_policies(path: Path | None = None) -> list[Policy]:
    policies_path = path or (repo_root() / "data" / "policies" / "policies.json")
    raw = json.loads(policies_path.read_text(encoding="utf-8"))
    return [Policy.model_validate(item) for item in raw]


def is_stale(policy: Policy, *, on: date) -> bool:
    if policy.effective_from > on:
        return True
    if policy.effective_to is not None and policy.effective_to < on:
        return True
    return False
