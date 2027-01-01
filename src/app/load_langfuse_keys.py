"""Load Langfuse keys from a Proton Pass Login item without printing them."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, MutableMapping

from app.domain_config import load_domain
from app.secrets import (
    MISSING_PASS_CLI,
    NOT_LOGGED_IN,
    child_environ,
    find_pass_cli,
    pass_cli_logged_in,
    resolve_child_command,
)

DEFAULT_VAULT = "Personal"
DEFAULT_LANGFUSE_HOST = "http://localhost:3000"
FetchField = Callable[[str], str]


def default_item_title() -> str:
    return load_domain().langfuse_project_name


def login_item_references(
    *,
    vault: str = DEFAULT_VAULT,
    item: str | None = None,
) -> dict[str, str]:
    title = item or default_item_title()
    return {
        "LANGFUSE_PUBLIC_KEY": f"pass://{vault}/{title}/username",
        "LANGFUSE_SECRET_KEY": f"pass://{vault}/{title}/password",
    }


def fetch_pass_field(pass_cli: str, reference: str) -> str:
    completed = subprocess.run(
        [pass_cli, "item", "view", reference],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"pass-cli could not read {reference}. "
            "Confirm the Login item title, vault Personal, and that pass-cli is logged in."
        )
    value = completed.stdout.strip()
    if not value:
        raise RuntimeError(f"pass-cli returned an empty value for {reference}")
    return value


def resolve_langfuse_host(
    *,
    override: str | None = None,
    environ: MutableMapping[str, str] | None = None,
) -> str:
    """Return LANGFUSE_HOST. Override wins, then existing env, then localhost."""
    if override and override.strip():
        return override.strip()
    target = environ if environ is not None else os.environ
    for name in ("LANGFUSE_HOST", "LANGFUSE_BASE_URL"):
        current = str(target.get(name) or "").strip()
        if current:
            return current
    return DEFAULT_LANGFUSE_HOST


def apply_langfuse_host(
    host: str,
    *,
    environ: MutableMapping[str, str] | None = None,
) -> None:
    target = environ if environ is not None else os.environ
    target["LANGFUSE_HOST"] = host
    if not str(target.get("LANGFUSE_BASE_URL") or "").strip():
        target["LANGFUSE_BASE_URL"] = host


def load_langfuse_keys(
    *,
    vault: str = DEFAULT_VAULT,
    item: str | None = None,
    host: str | None = None,
    fetch: FetchField | None = None,
    environ: MutableMapping[str, str] | None = None,
) -> dict[str, str]:
    """Return LANGFUSE_* values. Callers must not print the result."""
    refs = login_item_references(vault=vault, item=item)
    reader = fetch
    if reader is None:
        cli = find_pass_cli()
        if cli is None or not cli.is_file():
            raise RuntimeError(MISSING_PASS_CLI)
        if not pass_cli_logged_in(cli):
            raise RuntimeError(NOT_LOGGED_IN)

        def reader(reference: str) -> str:
            return fetch_pass_field(str(cli), reference)

    loaded = {name: reader(reference) for name, reference in refs.items()}
    target = environ if environ is not None else os.environ
    target.update(loaded)
    resolved_host = resolve_langfuse_host(override=host, environ=target)
    apply_langfuse_host(resolved_host, environ=target)
    loaded["LANGFUSE_HOST"] = resolved_host
    loaded["LANGFUSE_BASE_URL"] = str(target.get("LANGFUSE_BASE_URL") or resolved_host)
    return loaded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load Langfuse keys from a Proton Pass Login item")
    parser.add_argument("--vault", default=DEFAULT_VAULT)
    parser.add_argument(
        "--item",
        default=None,
        help="Login item title. Default: langfuse_project_name from config/domain.yaml.",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Override LANGFUSE_HOST. Default: existing env, otherwise http://localhost:3000.",
    )
    parser.add_argument(
        "--print-refs",
        action="store_true",
        help="Print the pass:// URIs only. Never prints secret values.",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = list(args.command)
    if command[:1] == ["--"]:
        command = command[1:]
    if args.print_refs:
        refs = login_item_references(vault=args.vault, item=args.item)
        for name, reference in refs.items():
            print(f"{name}={reference}")
        print(f"LANGFUSE_HOST={resolve_langfuse_host(override=args.host)}")
        return 0
    if not command:
        print(
            "usage: python -m app.load_langfuse_keys [--item TITLE] [--host URL] -- <command>",
            file=sys.stderr,
        )
        return 2
    try:
        loaded = load_langfuse_keys(vault=args.vault, item=args.item, host=args.host)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    env = child_environ()
    env.update(loaded)
    completed = subprocess.run(resolve_child_command(command), check=False, env=env)
    return int(completed.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
