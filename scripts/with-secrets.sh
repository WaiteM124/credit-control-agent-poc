#!/usr/bin/env bash
# Run a command with Proton Pass secrets when .env.pass exists.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ $# -eq 0 ]]; then
  echo "usage: scripts/with-secrets.sh <command> [args...]" >&2
  exit 2
fi

find_pass_cli() {
  if command -v pass-cli >/dev/null 2>&1; then
    command -v pass-cli
    return 0
  fi
  local windows_cli="/mnt/c/Users/Miles/AppData/Local/Programs/ProtonPass/pass-cli.exe"
  if [[ -f "$windows_cli" ]]; then
    printf '%s\n' "$windows_cli"
    return 0
  fi
  return 1
}

if [[ -f "$ROOT/.env.pass" ]]; then
  if ! PASS_CLI="$(find_pass_cli)"; then
    echo "pass-cli was not found on PATH or at C:\\Users\\Miles\\AppData\\Local\\Programs\\ProtonPass\\pass-cli.exe. Install Proton Pass CLI, then run \`pass-cli login\`." >&2
    exit 2
  fi
  if ! "$PASS_CLI" info >/dev/null 2>&1; then
    echo "pass-cli is installed but not logged in, or the session is invalid. Run \`pass-cli login\`, then \`pass-cli info\` to confirm the session." >&2
    exit 2
  fi
fi

PYTHON="${PYTHON:-python3}"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
  PATH="$ROOT/.venv/bin:$PATH"
  export PATH
fi

exec "$PYTHON" -m app.with_secrets -- "$@"
