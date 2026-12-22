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
is no separate user, filesystem view or network namespace, and no combined
limit across workers. Kernel flaws and
timing side channels are out of scope.

## Supervision

Run `python3 -B -m unittest discover -s examples/worker-recovery -v` on Linux. The separate watchdog process launches one fixed Python child in a new POSIX session with an empty inherited-data boundary (only LANG), closed inherited file descriptors except the coordinator's [presence lock](LEDGER.md#orphan-reconciliation), and no owner payload or logs. The coordinator keeps a dedicated stdin pipe open; EOF or unexpected input cancels, as does a 750 ms monotonic deadline. The watchdog kills its own child group and waits for actual child exit before emitting a fixed cleanup marker. Tests cover normal completion, hang, coordinator disconnect, actual abrupt coordinator death, unexpected input, and invalid mode. This is not a durable watchdog service, Docker orchestrator, authentication layer, or general executable runner. If the watchdog dies before the worker is confined, the worker can keep running and holds the presence lock until it exits. Combined resource enforcement and independently verified source-owner cleanup remain open. No live service access or credentials. Issue #34 remains open.
