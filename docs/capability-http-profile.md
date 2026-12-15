# Nexus API — experimental HTTP read profile 0.1

Status: nonproduction, provisional protocol profile. 2026-12-13. Source owner: GoreeCloud Mesh; Apache-2.0.

## Wire contract

HTTP/1.1 on an ephemeral IPv4 loopback port only. Use exact origin returned by the fixture. GET or HEAD /nexus/0.1/capabilities discovers only authorized capability descriptors. GET or HEAD /nexus/0.1/capabilities/{id} reads a synthetic status. IDs match ASCII [a-z][a-z0-9_]{1,100}; examples use existing Mesh fixture IDs, not final portable namespace syntax. No query string, escaped identifier, request body, redirects, CORS, proxy, external endpoint or write. No content negotiation in this profile. HEAD returns the equivalent response headers without a body. Version in the path; success object version "0.1". Unknown versions/routes return 404. All responses no-store; success application/json, structured failures application/problem+json with type about:blank, status and title. 401 includes WWW-Authenticate: Bearer, 405 includes Allow: GET, HEAD. Malformed host/body/proxy/origin metadata returns 400. Unknown and unauthorized reads share the same 404 shape. Protocol parser errors may close connections or return native HTTP errors; no universal problem-details claim.

## Authority and limits

Caller supplies two distinct ephemeral 32-byte hexadecimal test-only bearer values through the local factory; no default, live credential, disk or environment lookup. Exact loopback Host required. Transport checks both credentials in constant-time comparison and selects a separate scoped in-process API policy; owner harness still independently authorizes the shared synthetic service actor. This is scope isolation, not multi-tenant identity, token issuance, revocation, TLS or production authorization. No automatic fallback or persistent state. HTTP header maximum 4096 bytes, maximum 16 connections, one request per socket, bounded header/request/socket timeouts; no streaming or upgrades. Local HTTP is intentionally not a production security boundary. Close the listener and active HTTP connections after every test.

## Conformance and next steps

Run node --test examples/synthetic/capability-http.test.mjs and npm test on Node 24 with Python 3 available. Node and independent Python standard-library clients perform actual HTTP discovery/read and negative checks; Python receives test-only origin/token on stdin. A duplicate-auth test initially got 400 because the raw header-array client omitted Host; fixed the test to supply exact Host and verify 401 independently of host rejection. No assertions weakened. Source and fixture only; no public deployment, TLS, OAuth, Rust server, independent server, external SDK or release.

Normative design references: RFC 9110 (HTTP semantics), RFC 9457 (problem details), RFC 8259 (JSON). Future profile: typed schemas, portable IDs, JSON duplicate-name rejection, content negotiation, POST invocation with strict bounded parsing, independent owner implementation, authenticated TLS, identity/revocation, cancellation, concurrency and resource budgets, and conformance vectors. Do not infer mutation semantics from read profile. MIPS gates unchanged.
