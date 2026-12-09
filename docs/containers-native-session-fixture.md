# Containers native session routing fixture

Development-only dependency increment for Mesh #62, #34 and Containers
#6 / #226; independent of the legacy MCP draft #61. Reuses the current
owner-contract fixtures' strict context and cancellation validation.
No HTTP/MCP listener, executable invocation, enrollment, credential or
network routing is introduced. No production authority follows from
a passing fixture.

The fixture registers exact host/resource pairs with an immutable
read callback from trusted test configuration. The response is pinned
to the reviewed Containers development source 34b56dc (the binary
qualified by Containers' two-host native canaries), matching host,
resource and request. A sourceRef supplied by the test callback is
correlation metadata, not cryptographic provenance. There is no
fallback to another registered route or host inventory. A narrowly
bounded, exact Go encoder schema admits only the counts of one native
session, not a host census or a health claim. Reject unexpected
properties, extra/duplicate wire fields, incompatible flags and
inconsistent counters. No receipt, private path or credentials leave
the projection.

Independent Identity, Mesh, GoreeShield, Wardveil and owner policy
callbacks must all allow before the read and again before disclosure.
Session expiry and cancellation refuse. Callbacks and bindings are
fixture inputs only. Real authenticated identities, enrolled resource
mappings, source provenance, durable policy and revocation must be
established separately. One read per fixture stays charged until
the callbacks settle; this is not a global quota, hard deadline or
worker sandbox. Mesh #34 and #62 remain open. No public or private
network endpoint is configured.

Six focused Node tests passed on the laptop: exact host/resource route,
five gates (deny/error/revocation), schema and correlation refusal,
configuration/expiry refusal, cancellation/in-flight admission and
immutable route snapshot. Hosted complete regression qualification,
real source transport and policy integration remain pending.
