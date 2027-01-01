from __future__ import annotations

import logging

import pytest

from app.settings import Settings


def test_mask_before_model_defaults_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.delenv("MASK_BEFORE_MODEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.mask_before_model is True


def test_mask_before_model_opt_out_logs_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("MASK_BEFORE_MODEL", "false")
    with caplog.at_level(logging.WARNING, logger="app"):
        settings = Settings(_env_file=None)
    assert settings.mask_before_model is False
    assert "MASK_BEFORE_MODEL is off" in caplog.text
