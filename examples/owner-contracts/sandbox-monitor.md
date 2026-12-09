# UCLI sandbox monitor — synthetic Mesh candidate

Development only, source admission draft-candidate-only. Exact UCLI PR #24
head 1b932be65d03844c91e26aa7a59d17df9ae08652; ucli tree
f81599ce2e88e33daa7d9daa3d9827cc9444c6f7. All Python module blob IDs
are verified by the actual-source smoke before importing candidate code.
The smoke uses a fixed injected empty manager inventory, not the real
manager; no host workload state, paths, service names, descriptions,
arguments, payload output or credentials are collected or sent.

The adapter reuses the local synthetic harness and MCP bridge. Independent
injected Mesh, owner, privacy and security permissions default to denial.
No arbitrary caller inputs; byte-for-byte fixed idle receipt validation
rejects non-idle, failed, unavailable, unexpected, extra and duplicate
fields. Only status and observation time are projected; the bridge adds
its existing synthetic evidence metadata. This does not qualify live
Identity, GoreeShield or Wardveil controls, actual host health, automatic
repair, remote execution, export, network listeners or production MIPS.

Run node --test examples/owner-contracts/sandbox-monitor.test.mjs.
Run node examples/owner-contracts/sandbox-monitor-real.smoke.mjs ABSOLUTE_VERIFIED_SOURCE
only on a reviewed private, quiescent export of the exact pinned UCLI
package; fixed interpreter, sanitized environment, timeout and output cap.
Tests cover positive, all four policy denials, malformed input/output,
revocation, outage/recovery and late authorization. Source smoke uses
actual CLI/parser with synthetic observation; actual Linux isolation and
lifecycle tests are independently owned by UCLI. The initial MCP fixture
assertion missed the bridge's existing evidence_status/environment fields;
corrected expectation, not bridge behavior.

No hosted actual-source checkout until UCLI source is protected-main
admitted and the exact package pins are reconciled. Existing synthetic CI
includes the new .test.mjs through npm test. Keep UCLI registry
required-unqualified until protected source and Mesh gates are satisfied.

Re-pinned after independent kernel cgroup cleanup tightening; only sandbox.py
changed among the pinned package blobs. The receipt contract is unchanged.
Prior ddc4458 candidate smoke remains historical evidence; no protected source
admission or live-manager telemetry is added.

Updated candidate pin for fixed offline wheel build. New sandbox_build.py
and four modified module blobs verified. Monitor contract unchanged; build
commands are not exposed by this adapter. Earlier pins remain historical.

Re-pinned following UCLI security blocker CVE-2026-87766: workload
admission requires upstream Bubblewrap 0.12.0 or newer. Read-only monitor
receipt unchanged; synthetic idle is not backend or execution admission.
No live telemetry or production access qualified.

Reconciled protected crypto source and re-pinned combined draft UCLI package.
Sandbox runtime and receipt unchanged; no live telemetry, execution access
or promotion of candidate qualification.
