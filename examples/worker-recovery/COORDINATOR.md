# Fixed-code recovery composition

The synthetic coordinator reserves a durable admission lease before spawning the existing fixed-code watchdog, waits for actual watchdog exit and an exact expected cleanup marker, then settles that exact lease. On launch failure, unknown exit/output, or watchdog deadline, the lease is retained; no automatic replay or orphan clearance. No user-selected program or credential is accepted. The trusted fixed-code watchdog's marker is not independent cryptographic proof of cleanup; if the coordinator or watchdog dies, [operator reconciliation](LEDGER.md#orphan-reconciliation) remains necessary. No production service or container integration. Run the existing Python recovery test suite.

Settlement includes an explicit outcome, updating the persistent failure circuit atomically with lease clearance. Three confirmed failures open the circuit; uncertain cleanup retains the lease instead.

## Mesh Core control pipe

The [Go worker probe](../../docs/mesh-core-execution-experiment.md#supervised-linux-worker-probe) invokes the coordinator with isolated Python, the instance directory and fixed mode `ok`. The offline `--initialize` command in the probe documentation exclusively creates each new instance directory and its ledger. Normal invocations require an existing ledger. The parent holds stdin open without sending bytes. Data or EOF before admission refuses the launch. During supervision, disconnect closes the watchdog's stdin so it can terminate and reap the child. Only a recognized cleanup result permits settlement. Successful settlement and a connected parent are required to emit the single line `MESH_WORKER_READY` and exit zero. A disconnect can race with a completed read, so the Go executor independently checks cancellation before returning status. The `hang` mode is for local fault tests only.

In `status` mode the parent must pass a pipe as descriptor 3, holding one owner response. The coordinator never reads it. The result line is `MESH_WORKER_READY` or `MESH_WORKER_DEGRADED`.
