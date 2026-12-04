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

## Optional systemd user monitoring

The two reviewed units in `systemd/` are optional owner-local monitoring, not a network service. Verify that the diagnostic executable and its owner-only state directory already exist and that the user manager supports the sandbox settings. Inspect and verify the exact unit files with `systemd-analyze --user verify`, install them with mode 0600 in the existing user unit directory, reload the user manager, and run the oneshot manually before enabling any schedule. Keep the timer disabled until the owner authorizes unattended checks. The timer proposes a 15-minute interval, random delay up to 30 seconds, and persistent missed-run handling. It neither sends notifications nor changes provider records. Only the diagnostic receipt directory is writable under the system protection setting. A failed run records sanitized results when the doctor can persist them and produces a failed unit status. Disable the timer before removing or reverting the unit files; preserve history. Existing generic HTTPS monitoring remains separate.

## Receipt status evaluation

`gc-work-status` reads existing private receipts without network requests. It verifies the exact reviewed doctor source before reusing its schema validator. A receipt older than 35 minutes is stale. Consecutive failed observations spanning at least 10 minutes, without a healthy result or a gap exceeding 35 minutes, constitute confirmed failure. Shorter failure streaks are transient. A fresh successful observation indicates healthy. This is an observation threshold, not proof of continuous service outage or an SLA. Exit 0 means all healthy, 1 means nonhealthy status, 2 means status unavailable. A doctor source update requires requalification and pin revision. No alerts are sent by this evaluator.
