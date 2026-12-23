# Instance-bound route planning fixture

| Document control | Value |
| --- | --- |
| Internal document revision | rev.1 |
| Last edited | 2026-12-09T09:31:10-06:00 |
| Status | Development-only, no runtime admission authority |

Mesh owns integration routing. The existing owner-local adapter delegates to privately enrolled service clients; do not introduce another credential store. This pure fixture snapshots explicit trusted enrollment metadata (instance ID, HTTPS DNS origin, opaque credential reference and its exact instance/origin binding). Missing or mismatched configuration denies. An attempted route must match every bound field; redirect attempts deny. A positive plan supplies only the configured local metadata to a trusted host transport, with redirect policy error. Never expose the local planning result to an untrusted caller or log credential references; denial contains only a fixed reason. No credential values, URL paths, query strings or user records are accepted.

The fixture is intentionally restricted to DNS HTTPS origins and explicit ports; IP literals, IPv6, ambiguous numeric host spellings and non-HTTPS require separate qualified contracts. The hostname comparison is not DNS pinning or proof of network isolation. No network client, DNS resolution, socket, TLS peer verification, credential resolution, authentication or authorization is implemented. Real integrations must verify Identity's instance-bound active enrollment and permission, GoreeShield purpose/consent, owner-side credential custody, exact destination at connection time, trusted DNS/TLS/proxy behavior, redirect rejection and Wardveil independent capture. Never treat a caller-provided instance ID as trusted identity. No positive fixture result authorizes access to the owner's server.

Run targeted `node --test examples/owner-contracts/instance-route-binding.test.mjs` or existing `npm test`. Two synthetic independent instances and negative cases exercise fixed origin/credential matching and configuration immutability without network requests. See issue #169; Wardveil's independent observation evaluator is a separate security evidence boundary.
