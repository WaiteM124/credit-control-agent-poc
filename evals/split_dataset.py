#!/usr/bin/env python3
"""Write stratified development and holdout JSONL files from a combined dataset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.datasets import write_split
from app.domain_config import load_domain
from app.paths import repo_root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stratified development/holdout split")
    parser.add_argument(
        "--input",
        required=True,
        help="Combined JSONL of labelled cases. Each case needs expected.decision.",
    )
    parser.add_argument(
        "--stem",
        default=None,
        help="Output file stem. Default: the active domain name plus _cases.",
    )
    parser.add_argument(
        "--directory",
        default=None,
        help="Dataset directory. Default: the path in config/domain.yaml.",
    )
    args = parser.parse_args(argv)
    source = Path(args.input)
    cases = []
    for line_no, raw in enumerate(source.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        item = json.loads(line)
        if "expected" not in item or "decision" not in item["expected"]:
            raise SystemExit(f"{source}:{line_no} is missing expected.decision")
        cases.append(item)
    if not cases:
        raise SystemExit(f"{source} has no labelled cases")
    domain = load_domain()
    directory = Path(args.directory) if args.directory else domain.dataset_path()
    if not directory.is_absolute():
        directory = repo_root() / directory
    stem = args.stem or f"{domain.name}_cases"
    written = write_split(cases, directory=directory, stem=stem)
    print(json.dumps({split: str(path) for split, path in written.items()}, indent=2))
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))
