"""Test that all eval entry points can be invoked both ways.

This test ensures that:
1. `python evals/<file>.py --help` works (file path invocation)
2. `python -m evals.<module> --help` works (module invocation)

The file path form requires sys.path manipulation at the top of each entry
point. Without it, `from evals.` imports fail with ModuleNotFoundError.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EVALS_DIR = REPO_ROOT / "evals"

ENTRY_POINTS_WITH_HELP = [
    "acceptance",
    "compare_runs",
    "publish_langfuse",
    "run_model",
    "run_offline",
    "sample_size",
    "split_dataset",
    "upload_dataset",
]

ENTRY_POINTS_NO_HELP = [
    "compare",
    "judge",
    "prove_regression",
]


@pytest.mark.parametrize("module", ENTRY_POINTS_WITH_HELP)
def test_entry_point_file_path_help(module: str) -> None:
    """Test `python evals/<module>.py --help` works."""
    script = EVALS_DIR / f"{module}.py"
    result = subprocess.run(
        [sys.executable, str(script), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0, f"File path --help failed: {result.stderr}"
    assert "usage:" in result.stdout.lower() or "help" in result.stdout.lower()


@pytest.mark.parametrize("module", ENTRY_POINTS_WITH_HELP)
def test_entry_point_module_form_help(module: str) -> None:
    """Test `python -m evals.<module> --help` works."""
    result = subprocess.run(
        [sys.executable, "-m", f"evals.{module}", "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0, f"Module form --help failed: {result.stderr}"
    assert "usage:" in result.stdout.lower() or "help" in result.stdout.lower()


@pytest.mark.parametrize("module", ENTRY_POINTS_NO_HELP)
def test_entry_point_file_path_imports(module: str) -> None:
    """Test `python evals/<module>.py` at least imports successfully.

    These entry points don't support --help, so we just verify they import
    without ModuleNotFoundError by running with a quick timeout and checking
    they don't fail on import.
    """
    script = EVALS_DIR / f"{module}.py"
    code = (
        f"import sys; sys.path.insert(0, '{REPO_ROOT}'); "
        f"exec(open('{script}').read().split('if __name__')[0])"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=REPO_ROOT,
    )
    assert "ModuleNotFoundError" not in result.stderr, f"Import failed: {result.stderr}"


@pytest.mark.parametrize("module", ENTRY_POINTS_NO_HELP)
def test_entry_point_module_form_imports(module: str) -> None:
    """Test `python -c 'import evals.<module>'` works."""
    result = subprocess.run(
        [sys.executable, "-c", f"import evals.{module}"],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0, f"Module import failed: {result.stderr}"
    assert "ModuleNotFoundError" not in result.stderr
