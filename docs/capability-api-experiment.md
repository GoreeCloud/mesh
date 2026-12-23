# Capability-oriented API experiment

Status: isolated development experiment, not a released protocol. Working product name pending founder approval. Source owner: GoreeCloud Mesh. License: Apache-2.0. Date: 2026-12-13.

I intend to define a portable, versioned capability contract that can operate directly between services or through Mesh without requiring private GoreeCloud infrastructure. Existing HTTP semantics, OpenAPI, JSON Schema, RFC 9457 and MCP remain supported; new operations are logical types, not HTTP verbs. Owner authorization and data ownership are unchanged.

## Verified scope
The in-process fixture reuses the existing synthetic MCP bridge and owner harness. Request version 0.1 supports discover and read only. Discovery is filtered using a trusted host policy; the owner harness independently admits reads. Actor identity never comes from the request. Unknown operations and versions, arbitrary arguments, policy errors and asynchronous admission callbacks fail closed. Results contain synthetic status only. No listener, credentials, production connector, persistent store, real data, or external network is used. Run node --test examples/synthetic/capability-api.test.mjs.

## Planned scope and release gates
Define stable capability identifiers, input/output schemas, permissions, version negotiation and contract conformance. Map safe reads to HTTP GET where appropriate; use POST for queries or invocation, HTTP status and RFC 9457 for errors. Add independently tested HTTP client/server, limits and cancellation, TLS/OAuth authorization and tenant isolation. Later add preview, idempotent writes with conditional versions, explicit operation handles, event replay and backpressure, REST/MCP adapters and independent SDKs. Never advertise operations before their owner implements and authorizes them. No default connection to any founder-operated infrastructure.

MIPS: Mesh development fixture only; Identity, Wardveil and GoreeShield production qualification incomplete; UI and Open Sync applicability pending developer-console and state-scope design. AI and Notify optional integration designs pending qualification. No production MIPS, release or Stable-readiness claim. Threat model, independent interoperability, performance, security and privacy acceptance required.
