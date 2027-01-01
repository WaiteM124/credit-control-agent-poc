"""Run a command with Proton Pass secrets injected when `.env.pass` exists."""

from __future__ import annotations

import sys

from app.secrets import run_with_secrets


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--"]:
        args = args[1:]
    return run_with_secrets(args)


if __name__ == "__main__":
    raise SystemExit(main())
