from __future__ import annotations

import os
import time
from pathlib import Path

from app.retention import purge_exports, retention_for


def test_retention_is_set_for_each_environment() -> None:
    for environment in ("local", "staging", "production"):
        retention = retention_for(environment)
        assert retention.langfuse_days == 30
        assert retention.export_days == 30


def test_purge_exports_deletes_only_old_files(tmp_path: Path) -> None:
    reports = tmp_path / "evals" / "reports"
    var = tmp_path / "var"
    reports.mkdir(parents=True)
    var.mkdir()
    old = reports / "old.json"
    recent = var / "annotation_agreement.json"
    old.write_text("{}", encoding="utf-8")
    recent.write_text("{}", encoding="utf-8")
    old_mtime = time.time() - (40 * 86400)
    os.utime(old, (old_mtime, old_mtime))
    deleted = purge_exports(days=30, root=tmp_path)
    assert old in deleted
    assert not old.exists()
    assert recent.exists()
