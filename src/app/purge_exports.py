"""Delete annotation and eval export files older than the configured retention."""

from __future__ import annotations

import argparse
import json

from app.retention import purge_exports, retention_for
from app.settings import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Delete export files older than N days")
    parser.add_argument("--days", type=int, default=None)
    args = parser.parse_args(argv)
    settings = get_settings()
    days = args.days if args.days is not None else retention_for(settings.app_env).export_days
    deleted = purge_exports(days=days)
    print(json.dumps({"days": days, "deleted": [str(path) for path in deleted]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
