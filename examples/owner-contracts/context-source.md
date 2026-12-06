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
