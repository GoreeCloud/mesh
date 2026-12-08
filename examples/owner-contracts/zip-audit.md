# UCLI ZIP audit: synthetic status only

This test-only owner-contract fixture exercises the exact UCLI draft ZIP metadata
audit at source commit `ee600fc4f3d791bc94aabe0b0d958363bce9c23a`
and UCLI package tree `8fdbcdb16cdcfcd3481f11b6f4bdef84c2a373cc`.
It is not a production deployment, live Mesh enrollment or Identity
integration. Hosted tests exercise the adapter with an injected fixture;
the separate smoke invokes the exact nonroot UCLI CLI locally.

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

Run from a reviewed local Mesh checkout as nonroot on Linux:
`node examples/owner-contracts/zip-audit-real.smoke.mjs REVIEWED_UCLI_CHECKOUT`.
The fixed development source and clean package tree are inspected before
launch. The smoke creates and removes private synthetic files only.
Protected UCLI source admission and live authorization are separate gates.

Open Sync does not apply to this fixture: it retains or synchronizes no application state.
