# ADR-007: Run CodeQL analysis when code scanning is not enabled

**Status:** Accepted
**Date:** 2026-12-29

---

## Context

This repository is private. GitHub code scanning is not enabled, and repository settings must not be changed from this work. The default CodeQL Action uploads SARIF and then fails with "Code scanning is not enabled for this repository", even after a successful analysis. The same upload failure already occurs on `main`.

Skipping the job, or marking it `continue-on-error`, would hide both the configuration problem and any real findings.

## Decision

Keep the CodeQL job required and failing on real findings:

1. Run `github/codeql-action/analyze` with `upload: never` so the analysis writes SARIF locally.
2. Fail the job if `scripts/codeql_gate.py` finds any CodeQL result in that SARIF, or if no SARIF was produced.
3. Probe the code scanning API. If it can accept results, upload the SARIF with `github/codeql-action/upload-sarif`. If code scanning is not enabled, record that upload was skipped. Any other probe or upload failure still fails the job.

## Alternatives

- Enable code scanning in repository settings. That would restore the default upload path, but this change is not allowed to alter settings.
- Leave the default upload in place. The job would keep failing for a configuration reason unrelated to the code.
- Mark the upload as allowed to fail. That would also hide a genuine upload or analysis failure.

## Consequences

- Pull requests still get a CodeQL analysis and fail on findings.
- Alert history and pull-request annotations appear only after code scanning is enabled.
- If scanning is later enabled, the same workflow uploads without a further code change.
