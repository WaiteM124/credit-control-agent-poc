#!/usr/bin/env python3
"""Fail the CodeQL job when SARIF contains real findings.

The analysis must still run when GitHub code scanning is not enabled. This
gate reads the local SARIF files and exits non-zero if CodeQL reported a
finding. Diagnostic notifications are ignored.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _rule_levels(run: dict[str, Any]) -> dict[str, str]:
    levels: dict[str, str] = {}
    driver = ((run.get("tool") or {}).get("driver")) or {}
    for rule in driver.get("rules") or []:
        rule_id = rule.get("id")
        if not rule_id:
            continue
        default = (rule.get("defaultConfiguration") or {}).get("level") or "warning"
        levels[str(rule_id)] = str(default)
    return levels


def findings_from_sarif(payload: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    for run in payload.get("runs") or []:
        levels = _rule_levels(run)
        for result in run.get("results") or []:
            kind = result.get("kind")
            if kind in {"pass", "informational", "notApplicable", "open"}:
                continue
            rule_id = str(result.get("ruleId") or "")
            level = str(result.get("level") or levels.get(rule_id) or "warning")
            if level == "none":
                continue
            message = ((result.get("message") or {}).get("text")) or ""
            findings.append(f"{rule_id} [{level}]: {message}")
    return findings


def load_sarif_files(directory: Path) -> list[Path]:
    files = sorted(directory.glob("*.sarif"))
    if not files:
        raise FileNotFoundError(f"no SARIF files in {directory}")
    return files


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    directory = Path(args[0] if args else "sarif-results")
    try:
        files = load_sarif_files(directory)
    except FileNotFoundError as exc:
        print(exc)
        return 1
    findings: list[str] = []
    runs = 0
    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        runs += len(payload.get("runs") or [])
        for item in findings_from_sarif(payload):
            findings.append(f"{path.name}: {item}")
    if runs == 0:
        print("CodeQL SARIF contained no analysis runs.")
        return 1
    if findings:
        print(f"CodeQL reported {len(findings)} finding(s):")
        for item in findings:
            print(f"  {item}")
        return 1
    print(f"CodeQL: no findings in {len(files)} SARIF file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
