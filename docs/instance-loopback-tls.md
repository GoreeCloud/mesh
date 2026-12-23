# Instance-bound loopback TLS qualification fixture

| Document control | Value |
| --- | --- |
| Internal document revision | rev.3 |
| Last edited | 2026-12-15T07:30:00+00:00 |
| Status | Development-only actual loopback sockets |

Reuse the Mesh instance route-binding fixture. Two hard-coded fictional fixture identities (fixture-a and fixture-b) map solely to explicitly selected unprivileged IPv4 loopback ports. DNS, proxy, external route selection, arbitrary paths/methods, real credentials, persistent stores and remote authorization are absent. Explicit disposable TLS certificate trust and exact leaf fingerprint, hostname verification, TLS peer address and port must pass before constructing the fixed GET /healthz request and attaching a non-secret synthetic fixture marker. No redirect following, one in-flight probe per instance of the fixture, fixed two-second absolute timeout, bounded response headers/body and fixed result without raw remote content. Do not pass production certificates, tokens or private destinations.

The tests generate short-lived separate self-signed certificates and keys with the existing OpenSSL CLI in a disposable private temporary directory, bind only to 127.0.0.1 and remove the fixtures on completion. Test independent peers with matching enrollment, cross-instance and foreign-reference denial, same-name wrong leaf, wrong hostname, redirect denial, timeout and recovery, oversized response and external destination refusal. Accepted TCP sockets and HTTP requests are counted separately by the disposable recipients. Invalid route inputs open no observed fixture socket; a rejected TLS handshake can open a socket without sending an HTTP request; a redirect response opens no socket at the alternate fixture listener. These recipient counters are not an independent network collector and do not establish host-wide egress behavior. No custom crypto. Run `node --test examples/owner-contracts/instance-loopback-tls.test.mjs` with Node 24 and existing OpenSSL. Existing npm test includes the fixture.

A positive result is a bounded local transport experiment, not proof of real server enrollment, DNS pinning, proxy behavior, egress containment, live credential custody, application-level authorization, service semantics, or independent Wardveil capture. The synthetic marker is not an authorization credential. Production requires trusted owner-side destination and credential resolution, Identity and GoreeShield admission, revocation/rotation and source-bound state, DNS/TLS/proxy qualification and independent allowed/denied capture. Do not promote this fixture into a production client.

Source provenance: extracted unchanged implementation and tests from #172 head 7f74d90fe313580aa6a31516cf99bdd8b8566499 onto verified #170 main 4ad525428f88bc48ae6d55273fd4a479d88c0f7e. Historical six-platform evidence from #171 is not included or qualified by this fixture.
