# Synthetic context-source status contract

`ucli.context.source.status` is a development-only status projection of a
precomputed synthetic owner-local receipt. Not a registered UCLI CLI leaf,
live Mesh capability, real MIPS grant, worker invocation or health attestation.

Pins: UCLI PR #29 candidate 12c8c6e1fe95d9e94948391148c94120c74277db and
AI PR #45 candidate 1b806f739c207ce3122e95539d17f7ca2e5ffeab. Both are
unmerged; do not describe them as protected source releases. The local
smoke uses these exact clean checkouts, a fictional helper and a temporary
synthetic HOME, no real documents or credentials. It separately generates
clean, drift, outage and recovery receipts before constructing the status
adapter. The transport has no ability to invoke the subprocess.

Only the canonical compact JSON encoding (plus newline) of the exact
AI admission summary is accepted: six root records, two discovery records,
eight verified, all permission/transmission/repository-review flags false.
Anything else, including refusal, contradictory or extra fields, duplicates,
alternate encoding and oversize, returns unavailable. Only state and
observation time cross the synthetic harness. Observation time is the
projection time, not evidence of fresh acquisition. No raw receipt retained
by the adapter. No config, path, content, digest, approval, actor override,
command or other arguments are accepted by the MCP-shaped bridge. Mesh,
owner, privacy and security grants are independent deny-first fixture
callbacks, not deployed Identity, GoreeShield or Wardveil controls.

Run dependency-free unit checks with `node --test examples/owner-contracts/context-source.test.mjs`
and `npm test` in a reviewed checkout. Local integration qualification:
`node examples/owner-contracts/context-source-real.smoke.mjs /absolute/ucli-checkout /absolute/ai-checkout`.
The smoke requires exact clean candidate revisions; do not fetch unmerged
external candidates from the protected-main CI workflow. Add a hosted
exact-source smoke after the owning source revisions are protected and
independently qualified. Unit tests are covered by the existing fixture CI.
This is not the previously qualified systemd worker isolation test; the
synchronous local smoke has a direct-child timeout only. Live use requires
separate owner approval, source and worker qualification, authenticated
status provenance/freshness and actual policy enforcement. Never pass real
private context to this interface or publish its receipts.


## Authenticated synthetic receipt projection

The original unsigned adapter remains a shape-only test. The separate
authenticated adapter has no unsigned fallback. It verifies the canonical
JSON envelope (payload string and base64url signature, newline) and exact
ordered payload fields against a trusted, independently pinned Ed25519
SPKI public key using Node's standard crypto implementation. No private
key custody or new signing CLI is introduced. The signed payload binds
schema, synthetic domain, fixed capability, both exact source revisions,
128-bit random receipt ID, canonical acquisition completion time and the
exact synthetic admission summary. No private context, paths, config or
credentials are allowed. Only status and signed completion time are
projected; timestamp means the trusted signer asserted completion, not
an independently observed source revision.

A signed receipt must not be future dated and must be less than 60 seconds
old. The verifier rejects backward wall-clock movement after observation.
It synchronously consumes each receipt ID once, retains up to 256 live
IDs without evicting unexpired entries, and prunes expired IDs. At capacity
it refuses new receipts. No raw receipt is retained by the verifier.
The guard is per verifier instance, in memory, and not durable across
restart, reconstruction, multiple processes or hosts. It is not a
production anti-replay ledger. A signer can still lie about acquisition
completion or sign stale content with a new timestamp/ID. Real deployment
requires independently qualified owner-side signing immediately after
verified acquisition, authenticated key enrollment/rotation/revocation,
trusted clock and durable replay/freshness controls, exact source pins,
Identity/GoreeShield/Wardveil authorization, and explicit owner approval.
Test keys are ephemeral in-memory fixtures, never real credentials.
Current UCLI Crypto is classification-only; no competing signing CLI.
Run the added context-source-auth.test.mjs plus the existing fixture
suite and exact-source local smoke. Hosted tests use synthetic keys only.


## Durable replay fixture (separate opt-in authenticated adapter)

Reuse the transaction pattern of examples/worker-recovery/worker_ledger.py,
not its worker lease schema or database. The new owner-local fixture uses
Node 24's built-in SQLite on Linux (no package dependency). Explicit
initialization exclusively creates a separate owner-only database, returns
a random generation ID, and fsyncs its directory. Keep that generation
and approved public-key fingerprint in separately trusted configuration.
Never recreate missing state during verification. No migration/rotation
or restore interface is included. Use only a trusted quiescent local
filesystem and owner-only 0700 directory, 0600 single-link regular DB.

The durable authenticated adapter requires the directory and generation
in addition to the pinned key. A synchronous BEGIN IMMEDIATE transaction
rechecks schema, generation, key binding, bounded rows and clock
high-water, checks freshness, consumes exactly one ID and commits with
FULL synchronization before emitting status. Up to 256 live IDs, 60s
expiry, no live eviction, bounded database (1 MiB), 25ms lock timeout.
Any failure is unavailable, with no fallback to memory or unsigned
verification. A crash after commit but before publication may consume a
receipt without delivering status; never automatically retry it. The
original in-memory adapter remains a separate synthetic experiment.

This is not multi-host consensus, hostile same-UID tamper resistance,
trusted-clock attestation or protection against restoring an older valid
database/generation. Filesystem/SQLite durability depends on host storage.
Explicit initialization is not authorization to replace lost state.
Production requires approved lifecycle, independent durable anti-rollback
anchor, authenticated signer and clock, recovery/backup tests, actual
MIPS controls and protected owner source pins. Synchronous SQLite can
block the event loop; qualify isolated worker resource/cancellation
before live use. No live databases or credentials.

Run node --test examples/owner-contracts/context-replay-ledger.test.mjs
and npm test with Node 24 in a reviewed checkout. Tests use disposable
synthetic keys and private temporary SQLite files, including separate
process restart and simultaneous consumption.
