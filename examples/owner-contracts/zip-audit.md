# UCLI ZIP audit: synthetic status only

Revision: 2 · Last edited: 2026-12-09T18:31Z

This test-only owner-contract fixture exercises the exact protected UCLI ZIP metadata
audit at source commit `f7523b24dec7e45ab67b29b3a9091f2a2bbe7d1e`
and UCLI package tree `8fdbcdb16cdcfcd3481f11b6f4bdef84c2a373cc`.
It is not a production deployment, live Mesh enrollment or Identity
integration. Hosted tests exercise injected receipts and run the exact nonroot
UCLI command against two generated ZIP fixtures in the existing synthetic job.

The Mesh harness checks its own grant before the owner/Identity-shaped,
GoreeShield and Wardveil fixture gates. These grants are test inputs, not
live permissions. Missing, revoked or nonliteral grants deny; malformed,
ambiguous, oversized or unavailable receipts fail closed. The temporary
adapter-owned synthetic ZIP is never a caller input. No path, URL, upload,
file extraction, operations or credentials are accepted. No raw receipt
is returned or retained. Only `state` and `observed_at` are projected;
the existing MCP bridge adds synthetic fixture markers. An `ok` result
means the fixed fixture passed metadata checks, not archive content,
malware, extraction, live policy or general service health.

## Protected verification evidence

[Mesh #161](https://github.com/GoreeCloud/mesh/pull/161) merged at
`60c1127b95e2ff040f93d5b62f0378acbdd119f1`. The exact protected
[synthetic run](https://github.com/GoreeCloud/mesh/actions/runs/48062255914)
passed the fixed ZIP contract step with a nonroot CLI, once for an
acceptable metadata fixture and once for a flagged metadata fixture.
The step uses immutable UCLI commit and package-tree checks and does
not persist checkout credentials. This establishes the synthetic
Mesh/UCLI status boundary only; it does not qualify live enrollment or
change the release or installation state of either project.

## Reproduce the development smoke

Run from a reviewed local Mesh checkout as nonroot on Linux:
`node examples/owner-contracts/zip-audit-real.smoke.mjs REVIEWED_UCLI_CHECKOUT`.
The fixed development source and clean package tree are inspected before
launch. The smoke creates and removes private synthetic files only.
Protected UCLI source admission is verified. Live authorization remains separate.

Open Sync does not apply to this fixture: it retains or synchronizes no application state.
