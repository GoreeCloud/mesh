# Changelogs

## December 21, 2026 — Orphaned worker lease reconciliation

Added an operator command that settles a lease left behind by a crashed coordinator. It requires a kernel lock shared by the coordinator, watchdog and worker to be free, and a digest binding that lock to the exact lease. Leases from earlier versions, other boots and quarantined copies stay refused. See [orphan reconciliation](../examples/worker-recovery/LEDGER.md#orphan-reconciliation). Synthetic fixture only; no deployment or release.

## December 21, 2026 — Catalog publication and withdrawal

Added compare-and-swap publication of local catalog revisions to the development-only Go Core. Withdrawing an entry refuses new calls, cancels admitted work and suppresses its result, including for the supervised Linux worker probe. Existing fixed-registry constructors keep their behavior. See [publication and withdrawal](mesh-core-registry-experiment.md#publication-and-withdrawal). No owner-side revocation, durable state, deployment or release.

## December 3, 2026 — CLI-ADM contract candidate

Added source-pinned read-only CLI-ADM API/modern MCP development fixture, strict canonical response comparison, policy-gate and malformed-response tests, real process outage/recovery and source-specific hosted workflow. Local 268 Node and 21 worker tests passed; hosted evidence must be read live. No production release. Earlier verified engineering milestones are retained in [stability gates](stability-gates.md).
