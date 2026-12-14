# Nexus API — independent Rust portable read profile 0.2

Status: experimental, not a stable protocol or production service. 2026-12-13. Source owner: GoreeCloud Mesh. Apache-2.0.

The Rust implementation in examples/nexus-rust is independent of Mesh's JavaScript harness and uses the established Hyper HTTP parser, Tokio runtime, Serde and subtle constant-time comparison. It provides the earlier 0.1 synthetic wire profile and a new provisional 0.2 contract. Both use ephemeral IPv4 loopback HTTP/1.1 for tests only.

## Portable contract

GET or HEAD /nexus/0.2/capabilities returns a JSON catalog containing only the permitted descriptor. GET or HEAD /nexus/0.2/capabilities/{id} reads the descriptor's synthetic status. The portable ASCII identifier consists of at least three dot-separated segments; each starts with a lowercase letter, continues with lowercase letters, digits or hyphens, and cannot end in a hyphen. Total length is at most 100 bytes. No percent encoding, query, path traversal, external resolution or implicit namespace authority. Example fixture.alpha.status.read. The descriptor declares operation read, effect read-only, environment synthetic-local-only, input_schema and output_schema (JSON Schema 2020-12). The input schema allows only an empty object; this HTTP profile does not accept a body. Output schema describes the four projected status fields. A general-purpose schema validator is not implemented; the fixture uses fixed typed serialization and tests descriptor equality and output fields. Production namespace registration, semantic schema compatibility, independent validation and additional operations remain open.

Success envelope contains ok:true, version and capabilities or data. Error shape uses RFC 9457-style about:blank, title and numeric status; unknown and unauthorized IDs have the same response. Header/parser failures may yield native parser errors or connection closure. No negotiation, mutation, query, streaming, redirects or authentication issuer implemented. 0.1 remains compatible with the existing Python client; it is not silently redefined by 0.2.

## Run and verify

From examples/nexus-rust, use the installed Rust 1.99.1 toolchain:
- cargo +1.99.1 fmt --all -- --check
- cargo +1.99.1 clippy --locked --offline --all-targets -- -D warnings
- cargo +1.99.1 test --locked --offline --all-targets
- cargo +1.99.1 build --locked --offline
- python3 -B conformance.py

The test driver generates two distinct ephemeral credentials and passes them to the server on stdin; never reuse real secrets. It invokes both scoped 0.1 requests via the existing independent Python client, checks 0.2 descriptors and data, cross-scope denial, malformed requests, duplicate auth and HEAD. Server has a 30-second fixture lifetime and per-connection three-second timeout, 16 concurrent connections, 32 headers and 8192-byte parser buffer, no keepalive or upgrade. No credentials logged. Python driver terminates/reaps child. Build artifacts ignored. First Clippy run identified a single-pattern match; replaced with an explicit boolean success result and reran format, lint, unit and actual HTTP tests, without weakening assertions. Lockfile uses registry dependencies, Linux-target metadata reports 30 packages including this project and permissive declared licenses; this is not a notice audit or vulnerability certification. No cargo-audit/deny installed on the inspected host. Production review required.

No MIPS qualification, production TLS/Identity, real service data, release or deployment. Existing Node implementation remains unchanged; the two independent servers share a read-only wire profile, not a runtime. Next: independent schema validation, typed POST queries, compatibility vectors, and real authorization after threat-model review.
