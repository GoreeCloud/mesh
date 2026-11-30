# Universal MCP development fixtures

**Maturity:** isolated, nonproduction reference code only. The Mesh MCP dispatcher is an in-process JSON-RPC fixture and **not** a standards-certified or externally reachable MCP server. No sockets, credentials, production users, deployments, network transport, official client compatibility, persistent registry, signed token verification, GoreeShield consent engine or Wardveil threat-policy service are included.

## Scope
- `capability-registry.mjs`: versioned, immutable internal capability records; strict descriptor-based registration; deny-by-default scope/policy discovery and per-request actor snapshots.
- `mcp-dispatcher.mjs`: `2025-06-18` initialization and initialized notification; read-only `tools/list` and zero-argument `tools/call`; per-call reauthorization; bounded output, timeout, cancellation signal and in-flight admission. A noncooperative underlying promise retains its slot until settlement.
- `wardveil-health-mcp.mjs`: explicit injected transport to source-checked `/healthz` health response adapter; Mesh policy and independent local owner permit. The underlying development health endpoint is unauthenticated and **must not** be exposed to external agents as a production connector.
- `*.test.mjs`: negative security tests, protocol lifecycle, owner denials, failure containment and synthetic Wardveil source-shaped response acceptance.

Run the isolated tests with `node --test docs/*.test.mjs examples/mcp/*.test.mjs` from the repository root. They are included in the root `npm test` suite.

## Security and protocol gaps

Authorization callbacks and actor attributes are test fixtures, **not** production GoreeCloud Identity attestations. Synchronous policy functions can block the event loop, and uncooperative owners may hold capacity indefinitely despite timeout; safe production isolation must terminate abandoned workers. The demonstration does not implement the full MCP specification (resources, prompts, pagination, multi-version negotiation, official SDK, streamable HTTP, OAuth, SSE, sessions, progress and client compatibility). It does not implement input/output schema validation for arbitrary tools or enforce a signed tenant and audience claim. Do not enable external access or classify as Stable until the independent privacy, security, ownership, protocol and release gates pass.

Wardveil, GoreeShield, Identity, and GoreeCloud UI retain distinct platform responsibilities. Mesh must not acquire implicit administrator authority.

## Designated service authority status fixture

`service-authority-mcp.mjs` adds nine **synthetic-only** zero-argument status tools for OpenCloud, Paperless-ngx, Docmost, Mitra, Stirling PDF, Plane, Vikunja, NetBird and AdGuard Home. Each uses its own `<service>.status.read` scope, Mesh authorization, independent service-owner permit and exact fixed service dispatch. The only output is a service ID, an enumerated status, and `mode: synthetic-only`. No document, wiki, calendar, task, DNS, VPN, PDF or other private data is read; no subprocess, HTTP transport, credential, network listener or write is provided. Do not interpret synthetic status as real availability or native MCP support. Use the existing operator CLI and service-specific scoped interfaces for later qualified transport; do not reuse owner session credentials in a shared MCP service. Mitra native authentication, Docmost license boundaries, Paperless/AdGuard enrollment and production Identity/GoreeShield/Wardveil policies remain release gates. Run `node --test examples/mcp/service-authority-mcp.test.mjs` or the existing full `npm test` suite. No production activation.

### Owner-local stdio status qualification (not a shared MCP server)

The `local-service-status-mcp.mjs` executable reuses the registry and dispatcher, with explicit per-launch service scopes, fixed allowlisted owner CLI status/auth-check commands, bounded JSON-RPC frames, sequential stdio and no shell, public listener or raw child output. The operating-system owner is the trust boundary, **not** a production Identity assertion. Only run interactively as the authorized nonroot owner on VPS Mesh, with reviewed local CLI executables; never launch for other users, shared agents or remote clients. No service credentials are read by the bridge; it delegates to the existing private CLI, which may hold owner-wide privileges. This does not authorize exposing the bridge, app records, write methods, external MCP clients or remote transport. Mitra checks health only, not calendar authentication. A failed or missing credential is reported as not_verified. Run `node --test examples/mcp/local-service-status-mcp.test.mjs` and the complete suite before any isolated owner-local protocol smoke. No automatic deployment.
