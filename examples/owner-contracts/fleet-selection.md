# UCLI fleet selection — synthetic metadata status

Protected source 0d339df8ae9f7617443a73a918a9221034f9f4b7, exact ucli tree
13498832f70b80254755571e15d16af48a481f1e. Source is protected main via PR #19, not an approved production deployment. No live checkout or transport,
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
the adapter. No production qualification. Protected UCLI source pin verified; independent owner/Identity/GoreeShield/Wardveil grants, retention, source
authenticity, live scoped transport and acceptance remain separate gates.

Owner-local exact-source synthetic smoke: node examples/owner-contracts/fleet-selection-real.smoke.mjs REVIEWED_UCLI_CHECKOUT. Hosted workflow checks out this exact protected source with no persisted credentials; no live workspace or production authorization.
