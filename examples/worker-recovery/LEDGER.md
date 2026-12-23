# Durable worker admission ledger (synthetic-only)

Run `python3 -B -m unittest discover -s examples/worker-recovery -v` on Linux. The SQLite fixture serializes one fixed synthetic worker's admission across processes, uses SQLite's EXTRA synchronization, and preserves an outstanding lease and 16-start rolling 60-second budget across coordinator restarts on the same boot. State requires a trusted owner-only 0700 directory and a regular 0600 database. A changed boot, unresolved lease, missing existing state, or database error fails closed. No timeout automatically clears a lease. Settlement requires the exact lease and a trusted caller's actual OS-close observation; the fixture cannot verify that assertion itself. A crashed launch needs explicit [orphan reconciliation](#orphan-reconciliation). No authenticated supervisor integration or production deployment. The [Go probe](../../docs/mesh-core-execution-experiment.md#supervised-linux-worker-probe) opens the ledger with `create=False` and requires separate offline initialization. Existing Python fixtures default to creating the database on first use. All transactions open in SQLite read/write mode without implicit creation. [Quarantined backups](BACKUP.md) cannot authorize new launches. No personal data, credentials, or external service access. Issue #34 remains open.

The new synthetic schema includes a durable circuit: three unsuccessful settlements open it for one second, with one probe after cooldown (single outstanding lease), doubling failed-probe cooldown to 30 seconds. Successful settlement resets failures. The transaction requires an explicit boolean outcome and actual-close assertion; both state changes are atomic. Existing pre-circuit databases fail closed rather than auto-migrate; migration and operator recovery remain open. Test clocks are mocked only in tests. State is usable only on the boot that recorded it, until an operator [carries it across a reboot](#after-a-reboot).

## Orphan reconciliation

If the coordinator dies, its lease stays outstanding and blocks new launches.
An operator can settle it once every process of that launch has ended:

```sh
python3 -I -B examples/worker-recovery/worker_reconcile.py "${STATE_ROOT:?}/alpha"
```

It prints `MESH_ORPHAN_SETTLED` or `MESH_NO_OUTSTANDING_LEASE` and exits zero.
Any refusal is silent, exits 1 and leaves the lease in place. There is no
force option.

The proof is an exclusive kernel lock on `worker.presence` in the private
instance directory. The coordinator takes it before admission, and the watchdog
and worker inherit it. The kernel frees it only after all of them have exited,
including when the watchdog is killed and its worker survives. No timeout or
process ID is involved. While the lock is held, reconciliation refuses.

The coordinator also writes the lease's SHA-256 to that file before admission
commits. Reconciliation requires a match, so these leases stay outstanding:

- leases created without the lock, including by earlier versions;
- leases whose presence file was lost or replaced;
- leases from another boot, which need the [reboot procedure](#after-a-reboot);
- leases in a quarantined copy.

A settled orphan counts as a failure in the circuit, and its launch stays
charged. Reconciliation never starts or stops a process and never runs
automatically. If it keeps refusing, a process may still be running:
investigate, and do not delete the ledger or presence file.

Limits: the worker must be the reviewed fixed code, whose
[confinement](WATCHDOG.md#worker-confinement) stops it from releasing the lock.
An unconfined worker that closes inherited descriptors, or a process of the
same user that changes these files, defeats the proof. Use a local filesystem. This does not show that an external owner
service finished its own work.

## After a reboot

A ledger records the boot it belongs to, so after a restart every instance
refuses launches, including instances that stopped cleanly. For each instance,
an operator runs:

```sh
python3 -I -B examples/worker-recovery/worker_reconcile.py --after-reboot "${STATE_ROOT:?}/alpha"
```

It prints `MESH_BOOT_ADVANCED`, or `MESH_BOOT_CURRENT` if nothing was needed.
Any refusal is silent, exits 1 and leaves the ledger unchanged. It never runs
automatically.

Provisioning and every launch write a keyed hash of the machine ID and boot ID
to `worker.presence`. The command moves a ledger only if that hash shows its
recorded boot was an earlier boot of this machine, because then none of its
processes can remain. It refuses ledgers copied from another machine,
quarantined copies, and ledgers with no valid binding. That includes machines
without a usable `/etc/machine-id` and presence files written before this
binding existed.

A reboot grants no extra capacity:

- an outstanding lease is settled as a failure;
- each recorded launch is charged again from the time of the move, so a full
  launch budget needs another 60 seconds;
- an open circuit restarts its cooldown.

If the command is interrupted, run it again before the next reboot.

`scripts/qualify-ledger-reboot.sh` tests this in a disposable KVM guest, which
is hard-reset while a worker is running and later restarted cleanly. It needs
KVM, QEMU, Docker and a Debian or Ubuntu package source, and runs in hosted CI.
It does not cover power loss on physical storage.

A reset during a ledger write can leave a rollback journal. The read-only
summary then reports that inspection is unavailable, because it cannot apply
the journal. Opening the ledger with the reconciliation command applies it.

Limits:
cloned or restored virtual machines can share a machine ID, and this check
cannot tell them apart. Never run it on a clone while the original is running.
A copy made by the same user on the same machine also passes.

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
