# Nexus Agent Protocol — passport pinning experiment
Status: experimental, not an approved name, protocol, trust registry or release.
Owner: GoreeCloud Mesh; depends on the draft Nexus API portable read profile.
Apache-2.0; original isolated Node.js implementation, no extra dependencies.

The proposed agent profile would reuse Nexus capability descriptors, not introduce
a parallel API. This small offline experiment pins exact manifest bytes with
SHA-256. A consumer compares bytes against a digest obtained through a separately
trusted channel before accepting a previously reviewed descriptor. Any byte change
requires fresh verification. There is no canonical JSON claim. A pin is not
a signature, issuer identity, permission grant, schema validation, sandbox, or
authorization to execute. Never accept an expected pin from the same untrusted
source as the bytes. Production requires trusted owner binding, expiry/revocation,
signed manifests, bounded parsing, independent schema validation and owner-side
authorization at execution time. A verified pin alone cannot prevent prompt injection.
No network, MCP transport, live provider, user data or mutations are supported.

Run: node --test examples/nexus-agent/passport.test.mjs
