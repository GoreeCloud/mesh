# Durable worker admission ledger (synthetic-only)

Run `python3 -B -m unittest discover -s examples/worker-recovery -v` on Linux. The SQLite fixture serializes one fixed synthetic worker's admission across processes, uses FULL synchronization, and preserves an outstanding lease and 16-start rolling 60-second budget across coordinator restarts on the same boot. State requires a trusted owner-only 0700 directory and a regular 0600 database. A changed boot, unresolved lease, missing existing state, or database error fails closed. No timeout automatically clears a lease. Settlement requires the exact lease and a trusted caller's actual OS-close observation; the fixture cannot verify that assertion itself. No orphan reconciliation API, authenticated supervisor integration or production deployment. The [Go probe](../../docs/mesh-core-execution-experiment.md#supervised-linux-worker-probe) opens the ledger with `create=False` and requires separate offline initialization. Existing Python fixtures default to creating the database on first use. All transactions open in SQLite read/write mode without implicit creation. [Quarantined backups](BACKUP.md) cannot authorize new launches. No personal data, credentials, or external service access. Issue #34 remains open.

The new synthetic schema includes a durable circuit: three unsuccessful settlements open it for one second, with one probe after cooldown (single outstanding lease), doubling failed-probe cooldown to 30 seconds. Successful settlement resets failures. The transaction requires an explicit boolean outcome and actual-close assertion; both state changes are atomic. Existing pre-circuit databases fail closed rather than auto-migrate; migration and operator recovery remain open. Test clocks are mocked only in tests. State persists on the same boot, not across a reboot.

## Read-only recovery summary

The local `inspect_recovery(directory)` development helper opens an existing
private ledger in SQLite read-only mode, bounds the database and row counts,
checks the known schema, and returns a frozen redacted summary. It distinguishes
an unresolved lease, another boot, quarantined recovery and no recorded lease;
it also reports recorded start count and consecutive failures. It never
returns lease tokens or boot identifiers, creates missing state, settles a
lease, removes a worker or changes the launch budget. A summary is a point-in-time
observation, not permission to admit, proof of OS cleanup or authenticated
supervisor evidence. Trusted private-directory ownership remains a prerequisite.
The worker-recovery suite covers abrupt controller exit, unchanged database
bytes, redaction, quarantine and refusal of malformed or missing state.

The read-only inspector also rejects inconsistent circuit fields, outstanding
leases with no recorded launch, and future launch timestamps on the current
boot. It does not compare monotonic timestamps from a different boot or
quarantined backup against the current clock. These checks are diagnostic
only: no ledger repair, admission, or settlement occurs.
