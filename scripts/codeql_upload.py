#!/usr/bin/env python3
"""Decide whether GitHub code scanning can accept a SARIF upload.

The CodeQL analysis and findings gate always run. This helper only answers
whether the later upload-sarif step should run. If code scanning is not
enabled, it records that and exits 0. Unexpected API failures exit 1.
"""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from pathlib import Path


def _request(url: str, token: str) -> tuple[int, str]:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "langfuse-starter-kit-codeql",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, body


def scanning_available(api: str, repo: str, token: str) -> tuple[bool, str]:
    status, body = _request(f"{api}/repos/{repo}/code-scanning/analyses?per_page=1", token)
    if status == 200:
        return True, "code scanning analyses API is available"
    lowered = body.lower()
    unavailable = status in {403, 404} and (
        "code scanning is not enabled" in lowered
        or "advanced security must be enabled" in lowered
        or "not enabled for this repository" in lowered
        or "resource not accessible" in lowered
    )
    if unavailable or status == 404:
        return False, f"code scanning unavailable ({status}): {body.strip()[:300]}"
    raise RuntimeError(f"unexpected code scanning probe ({status}): {body.strip()[:300]}")


def _write_output(available: bool) -> None:
    output = os.environ.get("GITHUB_OUTPUT")
    if not output:
        return
    Path(output).write_text(f"available={'true' if available else 'false'}\n", encoding="utf-8")


def main() -> int:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not token or not repo:
        print("GITHUB_TOKEN and GITHUB_REPOSITORY are required to decide on SARIF upload.")
        return 1
    try:
        available, detail = scanning_available(api, repo, token)
    except RuntimeError as exc:
        print(exc)
        return 1
    print(detail)
    _write_output(available)
    if available:
        print("Code scanning is available; SARIF will be uploaded.")
    else:
        print("Skipping SARIF upload because this repository cannot accept code scanning results.")
        print("Local analysis and the findings gate already ran.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
