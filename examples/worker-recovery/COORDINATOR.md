# Fixed-code recovery composition

The synthetic coordinator reserves a durable admission lease before spawning the existing fixed-code watchdog, waits for actual watchdog exit and an exact expected cleanup marker, then settles that exact lease. On launch failure, unknown exit/output, or watchdog deadline, the lease is retained; no automatic replay or orphan clearance. No user-selected program or credential is accepted. The trusted fixed-code watchdog's marker is not independent cryptographic proof of cleanup; if the coordinator or watchdog dies, operator reconciliation remains necessary. No production service or container integration. Run the existing Python recovery test suite.

Settlement includes an explicit outcome, updating the persistent failure circuit atomically with lease clearance. Three confirmed failures open the circuit; uncertain cleanup retains the lease instead.
