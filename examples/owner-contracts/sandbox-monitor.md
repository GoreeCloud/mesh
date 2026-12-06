# UCLI sandbox monitor — synthetic Mesh candidate

Development only, source admission draft-candidate-only. Exact UCLI PR #24
head 9a19e5a093ee80ee1d167e12661a97d69c283c2f; ucli tree
badba5f2a3fd972d0991102af53cc83de91cbcbc. All Python module blob IDs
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
