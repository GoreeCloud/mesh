# Mesh Core — cooperative read-only execution experiment

Development-only in-process fixture. Reuses the immutable registry, selects exact instance/capability metadata and exposes only fixed ready/degraded status values. Trusted host supplies distinct Mesh and owner decision callbacks and one read-only synthetic callback. Unknown/malformed entries, denial, error, panic, unexpected status and post-read denial return a redacted unavailable result. No caller-selected callback, operation, payload, destination or timeout. A discovery result is never an invocation grant.

A single executor has one to four concurrent slots with a host-selected 10 ms to 2 second context timeout. Admission covers policy and read work; cancellation and context deadline return a fixed outcome, and the slot is retained until the actual callback chain returns. Capacity exhaustion returns busy, with no queue or retry. Both policies are checked before reading and again before exposing a result; completed reads cannot be undone. A stalled or hostile callback can exhaust slots indefinitely. There is no hard process deadline, global resource budget, OS sandbox, authenticated context, real revocation, durable ledger integration, external connection, persistence or live owner service. Trusted callbacks must be bounded, concurrency-safe and honor cancellation. Context timing is cooperative, not a hard real-time guarantee.

The cooperative executor uses only the Go standard library. The full Linux test suite also runs Python 3 with SQLite. Use Go 1.24.4 for CI compatibility and a C compiler for race detection. Do not treat a synthetic policy callback as actual source-owner authorization. No production use.

Run go test -mod=readonly -count=1 ./..., go test -mod=readonly -count=20 ./..., go vet -mod=readonly ./..., go test -mod=readonly -race -count=1 ./... and go build -mod=readonly -trimpath ./... from examples/mesh-core-go. Future work must qualify trusted Identity context, independently enforced owner contracts, OS isolation, production accounting, durable recovery and real transport.

## Cooperative shutdown
A trusted host may permanently close an executor by calling Shutdown with a wait context. Admission and active-call accounting share one mutex. Shutdown requests cancellation of every admitted call and waits for actual callback return, not merely the caller's cancellation outcome. A false result means work may still be active; a later call can observe successful drain. Concurrent and repeated shutdown calls are safe. New valid requests cannot be admitted after closure. A callback that ignores cancellation may remain active indefinitely. Shutdown is not process termination, crash recovery, durable accounting or a deployment service manager. No authority, network or permission changes.

## Supervised Linux worker probe

For [issue #34](https://github.com/GoreeCloud/mesh/issues/34), `NewWorkerExecutor` runs only `fixture.worker.status` version 0.2. A successful read means one disposable, fixed Python child exited successfully, the watchdog reported cleanup, the coordinator settled the exact lease, and both synthetic policies still allowed disclosure. It says nothing about the availability of any external service.

The trusted host selects the reviewed absolute path to `examples/worker-recovery`, a trusted Python 3 on PATH, and a private absolute state root. For each new instance, provision its ledger once while offline. For example, from the repository root, with `STATE_ROOT` set to an existing absolute directory that only your account can write to, provision the synthetic instance `alpha`.

```sh
python3 -I -B examples/worker-recovery/worker_coordinator.py --initialize "${STATE_ROOT:?}/alpha"
```

Provisioning creates a 0700 directory and refuses any existing path. Keep the same directories across restarts. Normal probes refuse missing state. Entire directory loss requires operator investigation because fresh provisioning cannot distinguish it from first use. Never automatically run initialization at startup or delete a ledger to resolve a refusal.

- Admission reserves one slot per instance before either policy, within the existing one-to-four slot executor limit. Use at least two slots to let another instance proceed during a stall. Separate executors sharing a state root also share a [limit of four workers](../examples/worker-recovery/WATCHDOG.md#limit-across-workers), and those sharing an instance directory share its [durable launch budget and failure circuit](../examples/worker-recovery/LEDGER.md).
- The coordinator receives no user payload or inherited credentials. It runs with isolated Python imports and only LANG in the environment. Only the exact success marker and exit code zero can produce ready. Output, paths and exception details stay out of the result.
- Caller cancellation, deadline or shutdown closes the coordinator's control pipe. The coordinator requests watchdog cleanup. The watchdog also enforces its own 750 ms worker deadline. Go allows three seconds for the coordinator to exit after cancellation, then requests forced termination. Go releases the slot after the process wait completes. A drained executor does not prove ledger settlement. Uncertain cleanup leaves an outstanding lease blocking new launches even across restarts.
- To roll back, stop admission, call Shutdown, retain the state directories, and disable this probe. Do not route refused requests to the cooperative callback as a fallback.

From `examples/mesh-core-go`, run `go test -race -count=1 -run 'TestWorker|TestReadyMarker' ./...` on Linux. The tests use private temporary directories, the real coordinator and watchdog, and a separate test double to verify control-pipe shutdown. Run the Python recovery suite from the repository root with `python3 -B -m unittest discover -s examples/worker-recovery -v`.

`NewPublishedWorkerExecutor` runs the same probe against a [catalog publication](mesh-core-registry-experiment.md#publication-and-withdrawal). Withdrawing an instance closes the control pipe of its running worker, as caller cancellation does. The coordinator settles the lease once the watchdog reports cleanup. The interrupted launch still counts against the durable launch budget and is recorded as a failure, so repeated withdrawals can open the instance's circuit. Entries other than `fixture.worker.status` never start a process.

## Confined owner status read

`NewOwnerStatusExecutor` serves one capability, `fixture.owner.status`, from a [catalog publication](mesh-core-registry-experiment.md#publication-and-withdrawal). After both policies allow a call, the trusted host fetches one owner response, and a [confined worker](../examples/worker-recovery/WATCHDOG.md#worker-confinement) parses it. The worker can answer only ready, degraded or unavailable.

- The only accepted contract is Wardveil's `wardveil.status.v1`: its exact encoding, a matching HTTP 200 or 503, and a source timestamp within 30 seconds of the local clock.
- The host checks only the HTTP status and a 256-byte limit. Neither the Go host nor the coordinator interprets the body.
- The response reaches the worker through a one-way pipe. Its filter allows reading that pipe and nothing else, so it still cannot open files, use the network or touch the presence lock.
- A failed fetch starts no worker and is not charged to the launch budget. A response the worker rejects counts as a worker failure. A degraded owner is a successful read.
- Withdrawal, cancellation and shutdown stop the fetch or the worker. The fetch callback must honor its context.

The package contains no network client. The host supplies the fetch callback and is responsible for the destination, credential, transport security, redirects and header checks. CI runs this path against the pinned, disposable Wardveil binary on loopback, including a credential of the wrong scope, withdrawal, outage and restart. Those local policies and loopback tokens are not GoreeCloud Identity or tenant authorization.

Limitations include cooperative in-process policies, trusted host paths and cleanup markers, operator-only [orphan reconciliation](../examples/worker-recovery/LEDGER.md#orphan-reconciliation), a [confined worker](../examples/worker-recovery/WATCHDOG.md#worker-confinement) with at most one owner response as input, a [limit on simultaneous workers](../examples/worker-recovery/WATCHDOG.md#limit-across-workers) that does not cover the program starting them, and no real Identity, tenant, privacy or source-owner authorization. No external services, writes to owner systems or production release are enabled.
