# Roadmap

**Next: a first Alpha of Mesh Gateway.** It is for one person on one Linux computer, and only reads unless its owner grants changes. Before it is published: a security scan, a test on a clean computer using only the [quick start](gateway-quick-start.md), and the founder's approval. There is no date.

1. Preserve existing synthetic and pinned Wardveil contract baseline.
2. Qualify CLI-ADM read-only actual-source disposable fixture; verify exact hosted checks and retain source pin.
3. Design actual source-owned authorization, minimized versioned real-data projection, secure worker isolation, privacy/security policies and revocation.
4. Qualify operational recovery, accessibility and signed distribution; obtain explicit release acceptance before deployment. See [stability gates](stability-gates.md) and [owner contracts](../examples/owner-contracts/README.md). No release date or Stable claim.

## Planned platform evolution

Build on the existing Gateway and Core experiments rather than rewrite them. The first Alpha remains the next release objective; the following stages are design targets, not implemented features or release commitments.

| Stage | Target | Acceptance gate |
| --- | --- | --- |
| Foundation | Reconcile source, CI and owner contracts | Exact revision evidence and required checks |
| Gateway Alpha | Clean Linux x86-64 installation and local read-only access; HTTP and mutations excluded | Security scan, scoped authorization and signed package qualification |
| Core and Trust | Capability registry, enrolled routing, confined execution and policy coordination | Owner-side authorization, revocation, cancellation and recovery |
| Connect and SDK | Portable manifests, connector lifecycle and versioned contracts | Source provenance, compatibility and negative conformance tests |
| Console and Graph | Accessible management and truthful dependency topology | Keyboard/accessibility and stale/denied/unknown-state checks |
| Coordination | Integrate qualified Flow and Relay interfaces | Durable checkpoints, idempotency, unknown outcomes and compensation |
| Nodes | Independently enrolled distributed execution | Private transport, isolation, revocation and partition recovery |
| Native clients | Mobile and desktop management | Platform-specific permissions, installation and accessibility |
| Advanced capabilities | Capability passports, progressive discovery, contract drift detection, privacy-aware routing, simulation and action receipts | Bounded, policy-authorized behavior and reproducible tests |
| Release qualification | Applicable MIPS and full security, recovery, compatibility and performance evidence | Verified current source revisions and explicit release acceptance |

Mesh owns integration, discovery, routing and cross-service coordination. [Flow](https://github.com/GoreeCloud/flow) owns user recipes and workflow execution; [Relay](https://github.com/GoreeCloud/relay) owns event transport and replay; [Gateway](https://github.com/GoreeCloud/gateway) owns reverse proxy and HTTP ingress. Mesh Gateway is the logical capability gateway, not a replacement reverse proxy. Owner services retain authorization and domain state; Nexus API and Nexus Agent Protocol retain portable contract ownership. Direct authorized service-to-service communication remains supported. AI assistance is optional; non-AI execution paths remain available.

Existing qualification work: [#19](https://github.com/GoreeCloud/mesh/issues/19), [#34](https://github.com/GoreeCloud/mesh/issues/34), [#62](https://github.com/GoreeCloud/mesh/issues/62), [#169](https://github.com/GoreeCloud/mesh/issues/169). Do not treat a private trial or a passing fixture as production qualification.
