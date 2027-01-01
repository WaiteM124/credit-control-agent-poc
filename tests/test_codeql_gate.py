import json
from pathlib import Path

from scripts.codeql_gate import findings_from_sarif, main


def test_codeql_gate_passes_clean_sarif(tmp_path: Path) -> None:
    payload = {
        "runs": [
            {
                "tool": {"driver": {"name": "CodeQL", "rules": [{"id": "py/sql-injection"}]}},
                "results": [],
            }
        ]
    }
    (tmp_path / "python.sarif").write_text(json.dumps(payload), encoding="utf-8")
    assert main([str(tmp_path)]) == 0


def test_codeql_gate_fails_on_finding(tmp_path: Path) -> None:
    payload = {
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "CodeQL",
                        "rules": [
                            {
                                "id": "py/sql-injection",
                                "defaultConfiguration": {"level": "error"},
                            }
                        ],
                    }
                },
                "results": [
                    {
                        "ruleId": "py/sql-injection",
                        "message": {"text": "Untrusted SQL"},
                    }
                ],
            }
        ]
    }
    (tmp_path / "python.sarif").write_text(json.dumps(payload), encoding="utf-8")
    assert findings_from_sarif(payload)
    assert main([str(tmp_path)]) == 1


def test_codeql_gate_fails_when_sarif_missing(tmp_path: Path) -> None:
    assert main([str(tmp_path)]) == 1
