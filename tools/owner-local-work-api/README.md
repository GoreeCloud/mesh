# Owner-local work API compatibility client

This optional Linux owner-local compatibility adapter delegates authenticated Vikunja and Plane API calls to an existing privately enrolled `gc-services` executable. It is not a shared Mesh transport, a new credential store, or a production-wide MIPS acceptance claim.

- Default API version v1; Vikunja v2 is explicit. Response JSON is provider-native (v1 and v2 have different pagination shapes).
- Plane paths must use an appropriate workspace-specific resource for project access. The unsupported bare workspace listing is rejected locally.
- Legacy URL/token environment overrides are ignored. Existing enrolled credentials remain private. Use the existing service CLI for credential enrollment; legacy credentials are not deleted.
- Writes require `--apply`; deletes additionally require `--allow-delete`. Impactful operations require `--confirm-impact`. `--dry-run` performs local validation only. No write is retried.
- GET can retry once on recognized HTTP 408/502/503/504 within a 22-second budget. Authentication, authorization, endpoint, method, conflict and rate-limit failures are not retried. Errors omit request paths, private response bodies and credential values.
- Default stdout preserves JSON consumption by existing owner-local scripts. Use `--quiet` for checks that need only an exit status. Responses and payloads use a private temporary directory.

Run the isolated synthetic regression suite with `python3 tools/owner-local-work-api/test_gc_work.py`. It uses an injected runner; no live provider data or credentials. Live read qualification is separate. Before deployment verify the target host, existing service client, owner identity, compatibility and rollback. Do not replace a production executable before testing the exact candidate. Preserve a private original and install atomically. The adapter has not qualified live write permissions, third-party MCP clients or shared multi-tenant Mesh authorization.

## Diagnostic receipts

Run `gc-work-doctor` as the authorized local owner after installing the reviewed executable alongside gc-work. It concurrently checks three fixed read-only routes and retains the latest 20 sanitized receipts in `~/.local/state/gc-work-diagnostics/history.json` (directory 0700, file 0600). Receipts contain timestamps, fixed check identifiers, status, bounded duration and failure categories, not request payloads or response bodies. Exit 0 means all checks passed, 1 means a check failed, and 2 means local diagnostic receipt persistence failed. Tests: `python3 tools/owner-local-work-api/test_gc_work_doctor.py`. No background scheduling or shared access is enabled.
