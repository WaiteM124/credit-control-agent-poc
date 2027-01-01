from evals.compare import case_differences


def test_case_differences_reports_rationale_and_confidence() -> None:
    left = {
        "cases": [
            {
                "id": "sw-approve",
                "predicted": {
                    "cost_code": "7200",
                    "decision": "approve",
                    "confidence": 0.95,
                    "rationale": "",
                    "error": None,
                },
            }
        ]
    }
    right = {
        "cases": [
            {
                "id": "sw-approve",
                "predicted": {
                    "cost_code": "7200",
                    "decision": "approve",
                    "confidence": 1.0,
                    "rationale": "Policy text supports 7200.",
                    "error": None,
                },
            }
        ]
    }
    diffs = case_differences(left, right)
    assert len(diffs) == 1
    assert diffs[0]["id"] == "sw-approve"
    changed = diffs[0]["changed"]
    assert isinstance(changed, dict)
    assert "confidence" in changed
    assert "rationale" in changed
    assert "cost_code" not in changed
