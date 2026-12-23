# Independent fixed-code worker watchdog (synthetic-only)

## Worker confinement

The watchdog runs only `worker_sandbox.py`. Before doing anything else, that
fixed worker confines itself and then checks that the confinement works. If
either step fails it exits unsuccessfully, and the probe reports unavailable.
There is no unconfined fallback.

- A kernel system-call filter (seccomp) allows private non-executable memory,
  sleeping, clock reads and exit. Every other call fails, including opening
  files, reading, writing, networking, starting processes and signalling.
- In `status` mode only, the worker can also read its standard input, a
  one-way pipe holding a single [owner response](../../docs/mesh-core-execution-experiment.md#confined-owner-status-read).
  It reads after confinement is confirmed and answers only through its exit code.
- The filter also covers the inherited [presence lock](LEDGER.md#orphan-reconciliation):
  the worker cannot close, unlock, write or map it, so it cannot fake its own exit.
- Address space is limited to 128 MiB and CPU time to 2 seconds. Core dumps
  are off, and other processes of the same user cannot attach to it.
- The kernel kills the worker if its watchdog dies.

This needs no privileges, daemon or container. A container started by Docker
would not inherit the presence lock, and starting one would give the
coordinator root-equivalent access to the Docker daemon.

Limits: Linux on x86-64 only; elsewhere the worker always fails. The Python
interpreter and its startup, before the filter is active, are trusted. There
is no separate user, filesystem view or network namespace. Kernel flaws and
timing side channels are out of scope.

## Limit across workers

At most four launches can exist at once below one state root, whichever
programs started them. The coordinator, watchdog and worker of a launch are
each limited to 128 MiB of address space, so all launches together can use at
most 1.5 GiB. In a measurement on December 22, 2026, one launch needed about
20 MiB of its own memory.

- Each launch holds one of four locked files, `worker.slot.0` to
  `worker.slot.3`, in the state root. The coordinator, watchdog and worker all
  share the lock, so an orphan keeps its slot until it has really ended.
- If no slot is free, the launch is refused at once. It uses none of the
  instance's launch budget and does not count as a failure.
- One instance can hold only one slot.
- The state root must belong to the account that runs Mesh, and no one else may
  be able to write to it. Otherwise every launch is refused.
- Do not delete slot files while Mesh runs. That would raise the limit.

The program that starts coordinators is not covered. A service should also have
one limit for everything together, such as `MemoryMax` in systemd. Separate
state roots have separate limits.

## Supervision

Run `python3 -B -m unittest discover -s examples/worker-recovery -v` on Linux. The separate watchdog process launches one fixed Python child in a new POSIX session with an empty inherited-data boundary (only LANG), closed inherited file descriptors except the coordinator's [presence lock](LEDGER.md#orphan-reconciliation), and no owner payload or logs. The coordinator keeps a dedicated stdin pipe open; EOF or unexpected input cancels, as does a 750 ms monotonic deadline. The watchdog kills its own child group and waits for actual child exit before emitting a fixed cleanup marker. Tests cover normal completion, hang, coordinator disconnect, actual abrupt coordinator death, unexpected input, and invalid mode. This is not a durable watchdog service, Docker orchestrator, authentication layer, or general executable runner. If the watchdog dies before the worker is confined, the worker can keep running and holds the presence lock until it exits. Independently verified source-owner cleanup remains open. No live service access or credentials. Issue #34 remains open.
