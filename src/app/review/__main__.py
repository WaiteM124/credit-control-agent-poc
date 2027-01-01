"""CLI for the local review queue and for adding a reviewed case to the dataset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.domain_config import load_domain
from app.review.queue import read_queue, write_queue
from app.settings import get_settings


def _dataset_path() -> Path:
    domain = load_domain()
    return domain.dataset_path() / "dev" / f"{domain.name}_cases.jsonl"


def cmd_list() -> int:
    settings = get_settings()
    rows = read_queue(settings)
    pending = [row for row in rows if row.get("status") == "pending"]
    print(json.dumps({"pending": len(pending), "items": pending}, indent=2))
    return 0


def cmd_add_to_dataset(invoice_id: str, cost_code: str, decision: str) -> int:
    settings = get_settings()
    rows = read_queue(settings)
    match = next((row for row in rows if row.get("invoice_id") == invoice_id), None)
    if match is None:
        raise SystemExit(f"no review item for {invoice_id}")
    case = {
        "id": f"reviewed-{invoice_id}",
        "input": match["invoice"],
        "expected": {
            "cost_code": cost_code,
            "decision": decision,
            "policy_ids": match.get("retrieved_policy_ids") or [],
        },
        "tags": ["reviewed", "human"],
        "source": "human-review",
        "licence": "CC0-1.0",
    }
    path = _dataset_path()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(case) + "\n")
    for row in rows:
        if row.get("invoice_id") == invoice_id:
            row["status"] = "added-to-dataset"
            row["reviewed_cost_code"] = cost_code
            row["reviewed_decision"] = decision
    write_queue(settings, rows)
    print(json.dumps({"added": case["id"], "dataset": str(path)}, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Human review queue")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    add = sub.add_parser("add-to-dataset")
    add.add_argument("--invoice-id", required=True)
    add.add_argument("--cost-code", required=True)
    add.add_argument("--decision", required=True, choices=["approve", "review"])
    args = parser.parse_args()
    if args.command == "list":
        return cmd_list()
    return cmd_add_to_dataset(args.invoice_id, args.cost_code, args.decision)


if __name__ == "__main__":
    raise SystemExit(main())
