# Owner-local work API compatibility client

This optional Linux owner-local compatibility adapter delegates authenticated Plane API calls to an existing privately enrolled `gc-services` executable. It is not a shared Mesh transport, a new credential store, or a production-wide MIPS acceptance claim.

- Plane API v1 only. Response JSON is provider-native; callers must inspect pagination.
- Plane paths must use an appropriate workspace-specific resource for project access. The unsupported bare workspace listing is rejected locally.
- Legacy URL/token environment overrides are ignored. Existing enrolled credentials remain private. Use the existing service CLI for Plane credential enrollment.
- Development 1.0.2-dev temporarily rejects every live non-GET operation before accessing the enrolled client or payload, even with `--apply`, `--allow-delete` and `--confirm-impact`. Explicit intent does not qualify provider-wide write exclusion. `--dry-run` remains local validation only, even when combined with `--apply`. See #175. This is a client-side defense, not a provider-wide fence: other clients, UI and direct API paths remain outside its protection. No live write is retried or admitted by this candidate.
- GET can retry once on recognized HTTP 408/502/503/504 within a 22-second budget. Authentication, authorization, endpoint, method, conflict and rate-limit failures are not retried. Errors omit request paths, private response bodies and credential values.
- Default stdout preserves JSON consumption by existing owner-local scripts. Use `--quiet` for checks that need only an exit status. Responses and payloads use a private temporary directory.

Run the isolated synthetic regression suite with `python3 tools/owner-local-work-api/test_gc_work.py`. It uses an injected runner; no live provider data or credentials. Live read qualification is separate. Before deployment verify the target host, existing service client, owner identity, compatibility and rollback. Do not replace a production executable before testing the exact candidate. Preserve a private original and install atomically. The adapter has not qualified live write permissions, third-party MCP clients or shared multi-tenant Mesh authorization.

## Diagnostic receipts

Run `gc-work-doctor` as the authorized local owner after installing the reviewed executable alongside gc-work. It checks one fixed Plane read-only route and retains the latest 20 sanitized receipts in `~/.local/state/gc-work-diagnostics/history.json` (directory 0700, file 0600). Receipts contain timestamps, fixed check identifiers, status, bounded duration and failure categories, not request payloads or response bodies. Exit 0 means all checks passed, 1 means a check failed, and 2 means local diagnostic receipt persistence failed. Tests: `python3 tools/owner-local-work-api/test_gc_work_doctor.py`. No background scheduling or shared access is enabled.

## Optional systemd user monitoring

The two reviewed units in `systemd/` are optional owner-local monitoring, not a network service. Verify that the diagnostic executable and its owner-only state directory already exist and that the user manager supports the sandbox settings. Inspect and verify the exact unit files with `systemd-analyze --user verify`, install them with mode 0600 in the existing user unit directory, reload the user manager, and run the oneshot manually before enabling any schedule. Keep the timer disabled until the owner authorizes unattended checks. The timer proposes a 15-minute interval, random delay up to 30 seconds, and persistent missed-run handling. It neither sends notifications nor changes provider records. Only the diagnostic receipt directory is writable under the system protection setting. A failed run records sanitized results when the doctor can persist them and produces a failed unit status. Disable the timer before removing or reverting the unit files; preserve history. Existing generic HTTPS monitoring remains separate.

## Receipt status evaluation

`gc-work-status` reads existing private receipts without network requests. It verifies the exact reviewed doctor source before reusing its schema validator. A receipt older than 35 minutes is stale. Consecutive failed observations spanning at least 10 minutes, without a healthy result or a gap exceeding 35 minutes, constitute confirmed failure. Shorter failure streaks are transient. A fresh successful observation indicates healthy. This is an observation threshold, not proof of continuous service outage or an SLA. Exit 0 means all healthy, 1 means nonhealthy status, 2 means status unavailable. A doctor source update requires requalification and pin revision. No alerts are sent by this evaluator.

## Optional private NTFY transition notifications

`gc-work-notify` consumes the reviewed, source-pinned local status evaluator and uses the existing private, write-only category-publisher credential for the fixed services topic on the local loopback NTFY endpoint. No credentials are copied, no provider records are included, and there is no fallback destination. Initial healthy and unchanged states are silent. Transient observations hold the prior alert state; confirmed failure or unavailable/stale observations produce a bounded fixed-text alert. Fresh successful observations clear the corresponding alert state. Recovery is announced once the Plane check is healthy. A private atomic transition latch is written before publication; definite HTTP rejection permits a subsequent attempt, while ambiguous delivery or a crash suppresses replay of the same state. This deliberately favors duplicate suppression over guaranteed delivery and does not provide exactly-once or device-receipt guarantees. A future status evaluator update requires source-pin requalification. `--test-delivery` is a deliberate, clearly labeled test notification; do not run it periodically. Validate the topic ACL, local credential file protections, exact source and unit syntax, then run the service manually. After explicit owner authorization, enable the diagnostic timer and the optional notification timer (15-minute interval, offset by two minutes with up to 30 seconds of jitter). The notification timer is separate so stale status can be detected independently of diagnostic execution. Use `systemctl --user disable --now goreecloud-work-api-notify.timer` and `systemctl --user disable --now goreecloud-work-api-health.timer` to stop unattended operation. Preserve local receipts and notification transition state.

## Single-provider transition

This release narrows the owner-local work client and health/notification check set to Plane. Previous multi-provider state is intentionally rejected rather than silently reset. Before upgrading an existing installation, pause both monitoring timers and services, review the private receipts and notification latch, and explicitly project only the existing Plane entries from the previous validated schema while retaining chronology and delivery state. Do not discard other services' data or enable new write permissions. Verify the exact candidate and updated source pins, fresh authenticated read, status evaluator, and timer state before resuming. No historical task import or service deployment is part of this source change.

## Advisory Plane preflight (development candidate)

The optional `gc-plane-preflight` command performs a bounded, authenticated, read-only two-pass inventory through the existing owner-local gc-work client. Provide the exact workspace slug, project UUID, reference, kind, and non-secret title/description. Example:

```sh
gc-plane-preflight --workspace example --project PROJECT_UUID --ref PLANE-EXAMPLE --kind requirement --title 'Example' --description 'Example requirement'
```

Complete project and item envelopes, project membership, item lifecycle and native external reference metadata are required. Duplicate references, normalized title/description matches, changing inventories, pending local write fences and unavailable metadata block the scan. Reuse candidates require exact direct readback; a no-conflict observation only returns review_required. Every result has write_enabled=false. No provider writes, credential enrollment, task migration or shared admission are implemented. Keep private text and secrets out of arguments and logs. The local nonblocking lock prevents overlapping scans by this owner; it does not coordinate other API clients. Client starts are spaced at least 1.5 seconds apart for a 60/minute provider limit, with a bounded overall deadline; lower provider limits, other callers and transport retries can still produce HTTP 429, which stops the scan without retry. Each read uses only its remaining scan budget; responses received or decoded after that deadline are refused. This is not distributed rate coordination or write eligibility. Before local deployment, review exact code, test synthetic fixtures, check existing fences without resetting them, retain an original executable, and verify the actual workspace through a read-only scan. Do not install the candidate automatically. Tests: `python3 -I -B tools/owner-local-work-api/test_gc_plane_preflight.py`.


## Native Plane write-admission experiment (fixture only)

Issue #175 tracks the unqualified provider-wide writer boundary. `plane-native-fixture/` contains a **synthetic-only** migration and native API exercise for exact local Plane v1.5.0, PostgreSQL 15.7 and Valkey images, pinned by image ID. Review the scripts before use. On an authorized disposable-test Docker host with the existing images, invoke:

```sh
timeout -k 15s 300s sh tools/owner-local-work-api/plane-native-fixture/run-native-fixture.sh
```

The runner creates a fresh, network-none PostgreSQL container with temporary data, and unprivileged Valkey and backend containers sharing its loopback-only namespace. No pulls, production credentials, host mounts, real records or published ports. The DDL requires the designated synthetic database and marker. It reserves canonical external references per workspace, includes deleted/archived/draft rows, prevents reserved identity changes and hard deletion, and rejects acquisition of reserved identities by updating ordinary rows. The hard-deletion and truncate protections could obstruct legitimate project/workspace deletion, retention workflows, and provider migrations; their production policy must be reconciled before admission. The fixture mocks background task dispatch only; it uses real APIKeyAuthentication, API endpoints, serializer, ORM, PostgreSQL and cache. It is not an independently authenticated production request.

Default mode replays all native migrations. Optional `GC_FIXTURE_MODEL_SYNC=1` uses current Django model sync instead, explicitly not a historical migration replay. On December 10, 2026 CST, the full migration sequence and candidate DDL succeeded, but the first API call failed because synthetic APP_BASE_URL/WEB_URL were unset. Corrected model-sync run passed native create, both independent reference/UUID lookups, same-project conflict (409), cross-project conflict (400), separate workspace, foreign/anonymous denial, ordinary update, source/ref immutability, source-only adoption rejection, invalid reference, project move/clear/hard-delete denial, tombstone exclusion, and barrier-synchronized concurrent cross-project POST (201/400, exactly one row). The corrected full-migration API run has not yet passed. Status codes are observations, not a guarantee that all 400 responses indicate conflict. The generic API error cannot authorize a retry.

No production migration, merge, installation, release, or write admission is granted. A real provider migration, fresh recovery evidence, explicit actor-specific reservation authorization (including already-authorized project members), conflict response semantics, PUT/bulk/UI and retention compatibility, and ambiguous-write reconciliation remain open. A privileged DB role can change database enforcement; fixture triggers do not substitute for access control. Preserve the existing write gates.

### Scoped actor and revocation experiment (December 12, 2026)

The retained Mesh fixture now adds a test-only guard on native API POST and
PATCH handlers (both `work-items` and deprecated `issues` routes).
The guard derives the actor and token from native API authentication,
locks the active token, user, eligible memberships and synthetic
token/workspace/project grant in a transaction, then checks expiry and
grant state before calling the original handler. No client-supplied actor
or grant is trusted. It also guards title-only PATCH of an existing reserved
reference. PUT is not exposed by either tested collection URL; HTTP 405
is a route observation, not proof all PUT or bulk paths are protected.

The fixture DDL recognizes ASCII case and the explicit Python strip
whitespace character set when identifying the reserved namespace, while
requiring the canonical raw source. Direct SQL alias adoption and
case/whitespace API aliases are rejected. Concurrent revocation is tested
with an actual PostgreSQL row lock and `pg_blocking_pids`: an already
authenticated writer waits for the revocation commit and is denied 403,
no reserved row persists, and explicit regrant restores the positive
control. An ordinary project member and an ungranted token of the same
owner cannot create, inspect a duplicate through POST, or PATCH the
reserved record; ordinary nonreserved writes still succeed.

This is an independent continuation in the retained Mesh integration
fixture, not a restoration of the deleted Plane source repository or a
provider patch. The synthetic grant table and test-only route wrappers
are never installed in production. UI, bulk, lifecycle, direct ORM authorization, cumulative request deadlines,
migration/rollback, fresh independent recovery and actual Identity/MIPS
integration remain unqualified. Keep the client write gate closed.
See Mesh #175.

### Bounded cancellation and reserved deletion experiment

The test-only POST/PATCH/DELETE wrapper sets transaction-local PostgreSQL
lock_timeout=1000ms and statement_timeout=2500ms. Known SQLSTATE 55P03
(lock not available) or 57014 (query cancelled) is mapped to a generic
503 only after the atomic scope unwinds. No automatic retry; reconcile
the exact reference and UUID before another request. These are
per-lock and per-statement bounds, not a cumulative request deadline.

Current and deprecated reserved DELETE routes refuse deletion, even for
the granted token; ordinary deletion remains available. The test checks
reserved-record readback after denial, a genuinely held grant lock,
native serializer save followed by real statement cancellation,
absence of the attempted row and exact UUID GET 404, restoration of
connection timeout settings, and a distinct successful subsequent
request. The existing revocation, namespace and conflict controls remain.

Current-model isolated PostgreSQL exercise passed on the exact candidate
with all temporary containers cleaned; 38 offline unit tests and 22
planner assertions passed. Historical migration replay of this changed
revision remains separately required. This is still a synthetic
experiment, not production authorization, deployed DDL, or a provider
patch. Do not apply fixture SQL to the live database.
