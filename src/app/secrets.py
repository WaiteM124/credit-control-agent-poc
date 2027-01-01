"""Load new secrets from process environment after Proton Pass resolution.

Existing keys such as LANGFUSE_* and LLM_API_KEY stay in `.env`. New API keys
and secrets are declared in `.env.pass` as `pass://` references and injected by
`pass-cli run`. This module never stores secret values.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from app.paths import repo_root

PASS_SCHEME = "pass://"
PASS_REFERENCE_SYNTAX = "pass://<vault-identifier>/<item-identifier>/<field-name>"
WINDOWS_PASS_CLI = Path(r"C:\Users\Miles\AppData\Local\Programs\ProtonPass\pass-cli.exe")
PASS_ENV_FILE = ".env.pass"
MISSING_PASS_CLI = (
    "pass-cli was not found on PATH or at "
    r"C:\Users\Miles\AppData\Local\Programs\ProtonPass\pass-cli.exe. "
    "Install Proton Pass CLI, then run `pass-cli login`."
)
NOT_LOGGED_IN = (
    "pass-cli is installed but not logged in, or the session is invalid. "
    "Run `pass-cli login`, then `pass-cli info` to confirm the session."
)


class MissingSecretError(RuntimeError):
    """Raised when a required new secret is missing or still an unresolved reference."""


def pass_env_path(root: Path | None = None) -> Path:
    return (root or repo_root()) / PASS_ENV_FILE


def declared_new_secret_names(path: Path) -> list[str]:
    """Return env var names declared in a pass reference file."""
    if not path.is_file():
        return []
    names: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name = line.split("=", 1)[0].strip()
        if name:
            names.append(name)
    return names


def unresolved_pass_reference(value: str) -> bool:
    return PASS_SCHEME in value


def require_new_secrets(
    *,
    env_file: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> None:
    """Fail closed if a declared new secret is missing, empty, or unresolved."""
    path = env_file if env_file is not None else pass_env_path()
    names = declared_new_secret_names(path)
    if not names:
        return
    values = environ if environ is not None else os.environ
    missing: list[str] = []
    unresolved: list[str] = []
    for name in names:
        raw = values.get(name)
        if raw is None or raw == "":
            missing.append(name)
            continue
        if unresolved_pass_reference(raw):
            unresolved.append(name)
    if not missing and not unresolved:
        return
    parts: list[str] = []
    if missing:
        parts.append("missing or empty: " + ", ".join(missing))
    if unresolved:
        parts.append("still a pass:// reference (run through pass-cli): " + ", ".join(unresolved))
    raise MissingSecretError(
        "Required new secret is not available. "
        + "; ".join(parts)
        + ". Load secrets with pass-cli; see docs/secrets.md."
    )


def find_pass_cli(
    *,
    path_lookup: str | None = None,
    windows_path: Path | None = None,
) -> Path | None:
    """Return pass-cli from PATH, then the default Windows install path."""
    found = path_lookup if path_lookup is not None else shutil.which("pass-cli")
    if found:
        return Path(found)
    candidate = windows_path if windows_path is not None else WINDOWS_PASS_CLI
    if candidate.is_file():
        return candidate
    return None


def pass_cli_logged_in(pass_cli: Path) -> bool:
    try:
        completed = subprocess.run(
            [str(pass_cli), "info"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    return completed.returncode == 0


PYTHON_COMMANDS = frozenset({"python", "python3", "py", "python.exe", "python3.exe"})


def resolve_child_command(
    command: Sequence[str],
    *,
    executable: str | None = None,
) -> list[str]:
    """Use this process's interpreter when the child command is python, python3 or py."""
    resolved = list(command)
    if not resolved:
        return resolved
    if resolved[0].lower() in PYTHON_COMMANDS:
        resolved[0] = executable if executable is not None else sys.executable
    return resolved


def venv_bin_dir(root: Path | None = None) -> Path | None:
    """Return the repo virtualenv Scripts or bin directory when it exists."""
    base = root or repo_root()
    windows = base / ".venv" / "Scripts"
    unix = base / ".venv" / "bin"
    if windows.is_dir():
        return windows
    if unix.is_dir():
        return unix
    executable = Path(sys.executable).resolve()
    if executable.parent.name.lower() in {"scripts", "bin"}:
        return executable.parent
    return None


def child_environ(
    *,
    environ: Mapping[str, str] | None = None,
    venv_dir: Path | None = None,
) -> dict[str, str]:
    """Copy the process environment and put the virtualenv first on PATH."""
    env = dict(environ if environ is not None else os.environ)
    directory = venv_dir if venv_dir is not None else venv_bin_dir()
    if directory is None:
        return env
    current = env.get("PATH", "")
    prefix = str(directory)
    if current == prefix or current.startswith(prefix + os.pathsep):
        return env
    env["PATH"] = prefix + (os.pathsep + current if current else "")
    return env


def build_pass_cli_command(
    pass_cli: Path,
    command: Sequence[str],
    *,
    env_file: Path | None = None,
) -> list[str]:
    args = [str(pass_cli), "run"]
    dotenv = repo_root() / ".env"
    if dotenv.is_file():
        args.extend(["--env-file", str(dotenv)])
    if env_file is not None and env_file.is_file():
        args.extend(["--env-file", str(env_file)])
    args.append("--")
    args.extend(command)
    return args


def run_with_secrets(
    command: Sequence[str],
    *,
    env_file: Path | None = None,
    pass_cli: Path | None = None,
    logged_in: bool | None = None,
) -> int:
    """Run a command, injecting Proton Pass secrets when `.env.pass` exists."""
    if not command:
        raise SystemExit("usage: python -m app.with_secrets -- <command> [args...]")
    resolved = resolve_child_command(command)
    env = child_environ()
    path = env_file if env_file is not None else pass_env_path()
    if not path.is_file():
        completed = subprocess.run(resolved, check=False, env=env)
        return int(completed.returncode)
    cli = pass_cli if pass_cli is not None else find_pass_cli()
    if cli is None or not cli.is_file():
        print(MISSING_PASS_CLI, file=sys.stderr)
        return 2
    session_ok = logged_in if logged_in is not None else pass_cli_logged_in(cli)
    if not session_ok:
        print(NOT_LOGGED_IN, file=sys.stderr)
        return 2
    completed = subprocess.run(
        build_pass_cli_command(cli, resolved, env_file=path),
        check=False,
        env=env,
    )
    return int(completed.returncode)
