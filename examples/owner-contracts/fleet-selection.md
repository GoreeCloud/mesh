# UCLI fleet selection — synthetic metadata status

Candidate source d7ff6d6159786808c2203e03670455bb6497f04c, exact ucli tree
594d3595c16b600db43711d9feeec27276eba549. Source is draft PR #19, not
protected main or an approved deployment. No hosted checkout of candidate,
network transport, identity enrollment, live workspace, raw receipts or
remote dispatch. Test-only adapter uses injected transport and fixed
ucli.fleet.selection capability. Mesh, owner, privacy and security permits
are independently mandatory; missing/invalid/late grants fail closed.
Exact bounded canonical receipt and state digest check. Projection only
state and observed_at. ok means two distinct selection metadata references;
degraded means absent or single reference. This does NOT establish actual
payload existence, runtime, recovery viability, release approval or health.
Malformed/unavailable returns generic unavailable. No paths, hashes,
versions, identities, commands, keys, updates, recovery or credentials leave
the adapter. No production qualification. Protected UCLI source pin,
independent owner/Identity/GoreeShield/Wardveil grants, retention, source
authenticity, live scoped transport and acceptance remain separate gates.

Owner-local exact-source synthetic smoke: node examples/owner-contracts/fleet-selection-real.smoke.mjs REVIEWED_UCLI_CHECKOUT. No candidate checkout in hosted workflow; no live workspace or production authorization.
