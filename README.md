# GoreeCloud Mesh

**Connect with purpose. Coordinate with control.**

## What works today

**Mesh Gateway** gives your AI app one connection to the apps you choose, instead of a separate connection to each. It looks things up. It cannot change anything unless you [permit it](examples/mesh-gateway-go/server/README.md#permitting-changes). You approve every tool before it can be used.

- **Try it:** [set it up on your computer](docs/gateway-quick-start.md) with the local read-only Alpha build profile. You need Linux and an AI app that supports MCP `2026-07-28`. HTTP and granted changes remain development-only modes, outside that profile.
- **How far along it is:** early development. There is no release yet. It is for one person at a time, and it has been tested on Linux x86-64 only.
- **Look closer:** the [Gateway reference](examples/mesh-gateway-go/server/README.md), its [limits](examples/mesh-gateway-go/server/README.md#limits) and the [security policy](SECURITY.md).

Everything below describes the larger plan for Mesh. Most of it is not built.

## The larger plan

**GoreeCloud Mesh** is GoreeCloud's proposed ecosystem-wide integration, interoperability, communication, orchestration, and control fabric. It is intended to connect and coordinate GoreeCloud applications, services, platforms, systems, and infrastructure with one another and with authorized external technologies.

| Document control | Value |
| --- | --- |
| Document type | Product vision and platform capabilities specification |
| Product | GoreeCloud Mesh |
| Responsible authority | GoreeCloud founder |
| Status | Founder-directed platform vision. The Mesh Gateway works in early development; the rest of the integration fabric is not built |
| Prepared | October 25, 2026 |
| Version | Not assigned |
| Internal document revision | rev.10 |
| Last edited | 2026-12-26T00:58:16+00:00 |
| Canonical repository | [`GoreeCloud/mesh`](https://github.com/GoreeCloud/mesh) |
| Related platform-family governance | Canonical six-platform MIPS requirement (OpenCloud); standalone repository retired |
| Document location | `README.md` |

**Source availability (December 13, 2026):** The former DNS, Gateway, VPN, Calendar and Identity source pins remain unavailable or unqualified. The new independent [Identity repository](https://github.com/GoreeCloud/identity) (repository ID 1494385774) exists; [draft PR #1](https://github.com/GoreeCloud/identity/pull/1) imports Keycloak 26.8.2. It is a replacement source, not the former verifier or an accepted Mesh contract. On December 22, 2026, the DNS, Gateway, VPN and Calendar source checks were retired and their fixtures removed ([#108](https://github.com/GoreeCloud/mesh/issues/108)). Other historical synthetic fixtures remain regression tests only. Wardveil and UCLI source-owned checks remain active. No unavailable or unqualified owner is treated as authorized or healthy.

**Work-management boundary (December 14, 2026):** The former task provider has been discontinued. OpenCloud Task Projects Markdown records are the interim authority; the first-party GoreeCloud Work service takes over only after Candidate and verified handoff. Historical owner-local work API source and regression evidence are not an active adapter or permission to invoke the retired service. Mesh must consume only independently qualified owner interfaces and must not implement a parallel task authority.

**Event transport ownership:** [GoreeCloud Relay](https://github.com/GoreeCloud/relay) is the independent owner of event-delivery contracts and transport primitives. Mesh remains the integration, discovery, authorization coordination and workflow-orchestration fabric; it consumes qualified Relay interfaces rather than implementing a parallel delivery engine. Notify retains notification-domain delivery and Open Sync retains application-state synchronization. Relay currently provides offline Go primitives only; no deployed Relay or Mesh transport, runtime integration, live identity, consent or production qualification is asserted.

**Engineering checkpoint:** [Evidence-based stability and release gates](docs/stability-gates.md) define safe implementation sequencing, ownership boundaries, and evidence required before claiming an operational Mesh capability.

**UCLI ADM development contract candidate:** The [source-pinned read-only UCLI ADM fixture](examples/owner-contracts/README.md#cli-adm-source-owned-read-only-development-contract) exercises the actual reviewed Go executable using disposable queue records, fixed stdio API and modern MCP reads, four independent local policy gates and minimal status projection. Local isolated tests passed; hosted qualification is tracked separately. No live integration fabric, actual household data, write orchestration or production MIPS approval.

**Nonproduction reference:** [Synthetic capability-discovery harness](examples/synthetic/README.md) exercises strictly local, read-only discovery, fail-closed authorization, bounded concurrency and opt-in redacted diagnostic evidence. It does not itself connect to any product.

**Source-owned development integration:** [Wardveil isolated health and scoped status v1 contracts](examples/owner-contracts/README.md) are exercised against the **actual SHA-pinned Wardveil Go development executable** in isolated hosted CI. Wardveil PR #26 added an opt-in third status-only bearer and source-observed status timestamp; Mesh PR #26 verifies the dedicated `/v1/status` contract, strict projection and header/body limits, denial of unauthorized event access, token rotation across controlled restart, outage/recovery, and in-memory private outcome diagnostics. Existing `/healthz` tests remain as a non-regression control. These are **not** a deployed service or a production connector: there is still no GoreeCloud Identity-based actor/tenant authorization, network TLS and process identity assurance, production secret lifecycle, privacy-policy acceptance or signed Stable release. [Mesh stability gates](docs/stability-gates.md) remain open.

**Identity development acceptance (historical):** The former source-pinned Identity verifier is unavailable. Local injected-verifier tests remain synthetic only; live Identity authorization remains an open release gate.

**Process deadline fixture:** [Fixed-code isolated synthetic owner](examples/synthetic/README.md) demonstrates a private Node child process with strictly bounded concurrent subprocesses, output and deadlines. Stalled or crashing child work can be forcibly terminated and capacity is retained until actual process closure. **Not an OS sandbox** or a deployable multi-tenant owner runtime; see [worker isolation issue #34](https://github.com/GoreeCloud/mesh/issues/34).

A [restricted modern stateless JSON-RPC request fixture](docs/mcp-modern-stateless-fixture.md) extends the synthetic bridge with 2026-07-28 request metadata, discovery, read-only tool listing and invocation, host-injected admission and fail-closed negative tests. It has no transport, OAuth, real user data or external-client compatibility evidence. Draft legacy MCP PR #61 remains independent and requires reconciliation.

## Experimental MCP-shaped read-only tool bridge

The new [in-process synthetic MCP-shaped tool bridge](docs/mcp-synthetic-tool-bridge.md) maps Mesh's existing fictional read-only status capabilities into deterministic tool descriptors and fail-closed calls, without accepting model-supplied actor identities. It is not an MCP transport or a deployed endpoint; compatibility with external AI clients is **unverified**. The latest protocol revision considered is 2026-07-28, and transport/authorization remains a separate acceptance gate.

## 1. Overview

GoreeCloud Mesh provides the intended common fabric through which heterogeneous technology can discover, connect, exchange information, coordinate actions, and participate in end-to-end workflows. It brings together **APIs, Model Context Protocol (MCP) integrations, webhooks, adapters, connectors, bridges, middleware, and appropriate mesh and integration technologies** under a coherent GoreeCloud ecosystem vision.

Its mission is to enable otherwise disparate components to operate cohesively, securely, and efficiently across organizational, technological, application, and platform boundaries. The platform should support both direct integration and mediated coordination, without requiring every participating system to use the same language, runtime, data model, vendor, or deployment environment.

**Scope of this document:** The founder's intended product role, integration coverage, relationships, and design considerations. This document does **not** assert that Mesh software, protocols, connectors, orchestration engines, or administrative controls are already implemented, operational, or approved as final technical interfaces.

## 2. Founder Vision and Objectives

Mesh is intended to serve as **the central integration, communication, orchestration, and control fabric for the entire GoreeCloud digital ecosystem**.

Its principal objectives are to:

- Unify first-party and approved third-party capabilities without obscuring their ownership.
- Make integration reusable, discoverable, manageable, and extensible.
- Enable secure, bidirectional exchange of data and authorized operations.
- Coordinate actions across software, services, platforms, systems, and infrastructure.
- Support intelligent workflow orchestration and end-to-end automation.
- Bridge incompatible protocols, interfaces, data formats, and deployment boundaries through appropriately designed adapters.
- Maintain portability and prevent avoidable lock-in to a single integration vendor or technology stack.
- Give operators visibility into the health, dependencies, and outcomes of integrations.
- Respect GoreeCloud's privacy-first, security-conscious, self-hosted and ownership-oriented principles.

## 3. Integration Coverage

Mesh is intended to handle all three integration relationship classes:

| Relationship | Intended capability | Illustrative scenario (not an implemented integration) |
| --- | --- | --- |
| **First-party → first-party** | Coordinate GoreeCloud applications, services, platforms, and infrastructure | A GoreeCloud service triggers a permitted workflow in another GoreeCloud service |
| **First-party ↔ third-party** | Connect GoreeCloud components with external providers, products, services, and ecosystems | A GoreeCloud app synchronizes an authorized subset of data with an external service |
| **Third-party ↔ third-party** | Orchestrate authorized interactions between independent external systems through Mesh | An event from one connected provider starts an approved action in another |

Connections may be one-way or bidirectional according to the capabilities, permissions, contracts, and data-handling constraints of the participants. **Bidirectional support is not permission to copy all data in both directions.**

Target environments include native apps, backend services, internal APIs, external APIs, self-hosted tools, local or remote infrastructure, third-party SaaS, and applicable device or edge systems. Each actual target requires a supported connector, access model, and validation.

## 4. Integration Mechanisms

The product vision encompasses a broad but coherent toolbox, selected by use case rather than mandating every mechanism for every integration.

| Technology | Intended role |
| --- | --- |
| **APIs** | Documented interfaces for authorized queries, changes, management, and service-to-service operations |
| **MCP** | Standardized, capability-scoped interaction with compatible AI clients, tools, resources, and services |
| **Webhooks** | Event-driven notification, workflow initiation, and managed inbound or outbound callbacks |
| **Connectors** | Reusable, provider-aware integration packages for specific systems or capabilities |
| **Adapters** | Protocol, schema, format, or behavior translation between otherwise incompatible interfaces |
| **Bridges** | Controlled connectivity across isolated technology, network, application, or organizational boundaries |
| **Middleware** | Intermediation such as validation, routing, transformation, policy integration, and compatibility handling |
| **Mesh technologies** | Suitable distributed service communication, discovery, routing, and coordination patterns |
| **Queues and event buses** | Decoupled asynchronous exchange, replay and recovery where warranted |
| **Workflow orchestration** | Multi-step actions, dependencies, approvals, retries, and compensating operations |
| **SDKs and native integration surfaces** | Programmatic or platform-native integration where appropriate |
| **SSH and other authorized control interfaces** | Governed operational administration where supported by the owning system |

This list is a **capability direction**, not a claim of selected software stacks, deployed brokers, exposed endpoints, or final protocol contracts.

## 5. Conceptual Platform Responsibilities

Mesh's intended responsibilities include:

1. **Integration discovery and inventory:** Identify supported participants, connectors, actions, event types, contracts, and current capability status.
2. **Connection lifecycle:** Establish, configure, test, pause, revoke, repair, and retire integrations with clear ownership and permissions.
3. **Communication and routing:** Deliver authorized calls, events, and messages to the intended participants, including appropriate request-response and asynchronous patterns.
4. **Interoperability and transformation:** Translate validated schemas and compatible semantics without silently changing meaning.
5. **Orchestration and automation:** Compose multi-system workflows with explicit inputs, dependencies, approvals, execution state, rollback or compensation plans, and traceable outcomes.
6. **Control and administration:** Expose appropriate, permission-aware controls for integration configuration, execution, monitoring, and troubleshooting.
7. **Observability and diagnostics:** Surface connection health, delivery outcomes, failures, retries, latency, and provenance at a level consistent with privacy requirements.
8. **Extensibility and portability:** Allow integration packages and protocols to evolve without unnecessary coupling to Mesh internals.

### Conceptual data and control flow

```text
GoreeCloud / External Producers
            |
    Supported APIs, Events,
   MCP, Webhooks, Connectors
            |
    GoreeCloud Mesh Fabric
  [Discovery | Routing | Adapters]
  [Orchestration | Monitoring]
            |
    Authorized Operations / Events
            |
GoreeCloud / External Consumers

Cross-cutting integrations:
- GoreeCloud Identity: identity and authentication
- GoreeShield: privacy controls and data handling
- Wardveil: security, threat defense, monitoring
- GoreeCloud UI: approved user experience conventions
```

This diagram expresses **conceptual responsibilities only**, not a deployed topology. A single central control fabric need not mean a single runtime, centralized data store, mandatory network hop, global credential, or unrestricted administrative authority.

## 6. Relationship to the Mandatory Integrated Platform Systems (MIPS)

**Founder direction, updated December 8, 2026:** GoreeCloud Mesh is one of **six Mandatory Integrated Platform Systems (MIPS)**. Open Sync joins the original five under the December 8 mandate; the standalone MIPS repository remains retired.

| Platform | Designated repository | Distinct domain |
| --- | --- | --- |
| **GoreeCloud UI** | [`GoreeCloud/gc-ui`](https://github.com/GoreeCloud/gc-ui) | Unified interface, design and user experience authority |
| **Wardveil** | [`GoreeCloud/wardveil`](https://github.com/GoreeCloud/wardveil) | Cybersecurity, threat detection, defense and incident response |
| **GoreeShield** | [`GoreeCloud/goreeshield`](https://github.com/GoreeCloud/goreeshield) | Privacy management, privacy controls and data-handling protections |
| **GoreeCloud Identity** | [`GoreeCloud/identity`](https://github.com/GoreeCloud/identity) — new replacement repository; import draft | Identity management, authentication and identity-related integration; source and operational integration acceptance remain blocked |
| **Open Sync** | [`GoreeCloud/open-sync`](https://github.com/GoreeCloud/open-sync) | Cloud application-state synchronization and recovery; distinct from general file sync and Mesh orchestration |
| **GoreeCloud Mesh** | [`GoreeCloud/mesh`](https://github.com/GoreeCloud/mesh) | Integration, interoperability, communication, orchestration and cross-platform control |

**Source availability notice (December 13, 2026):** Identity remains the designated authority. The former public source was deleted December 12; the new independent repository and import draft were verified December 13. Source availability does not qualify a replacement owner API, trusted issuer, credentials, tenant/resource authorization, revocation or operational deployment. Historical removal is not a prohibition on restoration or replacement. Missing source-dependent acceptance remains unresolved, not waived. Mesh must not substitute itself as the identity authority.

Mesh **coordinates** approved interfaces across the other platforms; it does **not** replace their respective authorities, independently grant identities or permissions, define privacy policy, implement malware defense, become the UI design authority, or own Open Sync's application-state synchronization. Each owning application or system remains responsible for enforcing its own protected operations.

**Canonical MIPS requirement aligned and verified (December 8, 2026):** The authoritative OpenCloud requirement `GoreeCloud/Requirements/Requirement - Mandatory Integral Platform Systems (MIPS).md` was updated in place, retaining its historical filename and file identity. It defines six platforms, including Open Sync and Mesh, and requires a verified applicability disposition for each before **Anchor** release eligibility. This governance correction does **not** certify that consumer integrations, test evidence, or automated release enforcement already exist.

## 7. Trust, Security, and Privacy Boundaries

Mesh should facilitate integration without creating an unchecked superuser or unrestricted data-export channel. Detailed designs and interfaces are to be specified and approved separately. Appropriate controls include:

- **Authentication and authorization:** Use GoreeCloud Identity and system-specific delegated identity mechanisms as applicable. Validate permissions at each protected operation.
- **Privacy:** Apply GoreeShield requirements, data minimization, consent or lawful-basis boundaries, retention limits, and appropriate redaction to each participating flow.
- **Security:** Apply Wardveil-relevant monitoring and defense without treating monitoring as a substitute for secure implementation.
- **Scoped secrets:** Avoid shared global credentials; protect tokens and credentials, enable rotation and revocation, and minimize granted scopes.
- **Secure transport and boundary crossing:** Authenticate webhook senders, protect traffic and sensitive payloads, restrict destinations, and prevent unauthorized network reachability.
- **Safe automation:** Require explicit scope and appropriate approval for consequential actions; preserve auditability and permit cancellation or recovery where feasible.
- **Abuse and failure resistance:** Address replay, duplicate messages, loops, unsafe retries, injection, rate limits, bounded resource use, and dependency outages.
- **Data integrity:** Define source-of-truth rules, conflict handling, provenance, idempotency and synchronization semantics before claiming reliable bidirectional sync.
- **Safe defaults:** Do not expose endpoints, SSH control, MCP tools, or third-party data access publicly merely because integration is supported.

## 8. Technical and Operational Design Considerations

The following are **design considerations**, not verified implementations or binding selections:

- **Contracts:** Document connector capabilities, versions, schemas, endpoints, permissions, events, limits, error formats, and compatibility policies.
- **Execution modes:** Assess synchronous operations, event-driven processing, scheduled workflows, polling only where necessary, and offline/degraded cases.
- **Lifecycle management:** Provide onboarding, test connection, key rotation, reconnection, health checks, suspension, migration, and clean revocation.
- **Reliability:** Specify timeouts, retry bounds, dead-letter handling, backpressure, tracing, partial completion and recovery for each delivery pattern.
- **Portability:** Avoid coupling to one proprietary provider; support self-hosted deployments and open, documented contracts where possible.
- **User experience:** For any administrative user interface, follow GoreeCloud UI authority and accessibility requirements.
- **Governance:** Keep integration ownership, data-flow approval, privacy/security evidence, release acceptance, and ecosystem dependencies traceable to their actual authoritative records.

## 9. Proposed Verification and Acceptance Areas

Prior to declaring a specific capability implemented, gather appropriate evidence for:

| Area | Acceptance evidence to obtain |
| --- | --- |
| Connection establishment | Authenticated successful connection under supported deployment conditions |
| Permissions | Allowed actions succeed and denied actions are rejected across trust boundaries |
| Interoperability | Contract conformance and correct data/schema translation |
| Bidirectional exchange | Conflict handling, loop prevention, consistency, duplication, and recovery tests |
| Orchestration | Multi-step success, failure, compensation, and approval-path tests |
| Resilience | Offline/outage behavior, retry limits, restart recovery, and safe reconnection |
| Privacy and security | Data minimization, secret handling, authorization, audit, abuse prevention |
| Operations | Accurate monitoring, alerts, logs, configuration control, and connector revocation |
| Compatibility | Supported clients, hosts, APIs, protocol versions, and upgrades tested |

No acceptance item is marked as passed by this document.

## 10. Open Decisions and Dependencies

Before implementation details or release status can be asserted, resolve:

- The approved Mesh architecture, runtime decomposition, self-hosting model, and supported operating environments.
- Initial connector and protocol priorities, integration registration model, and control-plane boundaries.
- The first stable API, webhook, MCP, event, and workflow contracts and their version policy.
- How consent, identity, permission delegation, logging and incident reporting integrate with the other MIPS.
- Trust-boundary, data-residency, encryption and retention requirements per integration class.
- Product-level assessment and implementation of the canonical six-platform MIPS Anchor release prerequisite, including integration and non-applicability evidence.
- Implementation milestones, test evidence, supported deployment targets, and release-readiness criteria.

## 11. Related Records

- [GoreeCloud Mesh repository](https://github.com/GoreeCloud/mesh) — owner-designated product repository.
- `GoreeCloud/Directive.md` — governing GoreeCloud operating instructions (OpenCloud).
- `GoreeCloud/Instructions/GoreeCloud-Document-This-Documentation-Protocol.md` — founder-directed documentation protocol (OpenCloud).
- `GoreeCloud/Requirements/Requirement - Universal Integration and Control Support.md` — ecosystem interoperability and integration requirement (OpenCloud).
- `GoreeCloud/Requirements/Requirement - Mandatory Integral Platform Systems (MIPS).md` — authoritative OpenCloud six-platform requirement (historical filename retained; private record).

**Change-control note:** This README captures current founder product direction and reflects the separately verified correction of the canonical six-platform MIPS requirement. It does not itself approve final technical architecture, demonstrate functioning integrations, or certify a release.

## License

The GoreeCloud-controlled source and documentation in this repository are provided under the [Apache License, Version 2.0](LICENSE). Third-party product names, trademarks and referenced technologies remain subject to their respective owners' rights. This license does not imply permission to access real GoreeCloud accounts, services, infrastructure, or protected data.

**Independent deployment isolation fixture:** [Instance-bound route planning](docs/instance-route-binding.md) tests explicit enrolled destination and credential metadata, without network access or authorization. Runtime transport and independent evidence qualification remain required.

**Independent loopback TLS fixture:** [Instance-bound loopback TLS](docs/instance-loopback-tls.md) exercises disposable local peers, explicit fixture certificate trust and fixed bounded health requests. This is not a production transport or proof of authorization.

**Mesh Core development experiment:** [Immutable capability registry](docs/mesh-core-registry-experiment.md) explores an offline bounded Go index and policy-filtered discovery without production authority.

**Mesh Core development experiment:** [Cooperative read-only execution](docs/mesh-core-execution-experiment.md) exercises separate synthetic policy checks, bounded admission and cancellation. The optional [Linux worker probe](docs/mesh-core-execution-experiment.md#supervised-linux-worker-probe) connects the executor to a fixed child process and durable per-instance admission ledger.

**Mesh Identity development experiment:** [Identity access-token check](docs/mesh-identity-token-experiment.md) verifies who is calling before the Mesh decision. No real issuer or caller uses it.

**Mesh Gateway development experiment:** [Token and search proof](docs/mesh-gateway-u0-proof.md) measures the planned five-tool MCP surface offline. It has no server. Its token and search goals are met in a first test.

**Private read-only Gateway (development):** [One MCP connection](examples/mesh-gateway-go/server/README.md) to several apps, for one person. Changes are off unless the owner grants them. Web access with sign-in is optional and has not been used publicly.

**OpenCloud adapter (development):** [Read-only MCP access](examples/opencloud-mcp/README.md) to exact files and folders, for one private client. No write tools or listener.

**Server status adapter (development):** [One read-only health check](examples/server-status-mcp/README.md) for a Linux server, for one private client. It lists problems first and cannot change anything.

**NetBird device adapter (development):** [Which VPN devices are online](examples/netbird-mcp/README.md), for one private client. It names only listed devices and cannot change anything.

**Cloudflare Pages adapter (development):** [When each website was last deployed](examples/cloudflare-pages-mcp/README.md) and whether it worked, for one private client. It cannot change anything.

**SearXNG adapter (development):** [Web search](examples/searxng-mcp/README.md) through your own SearXNG, for one private client. Searches leave your network.

**Porkbun adapter (development):** [When a domain expires](examples/porkbun-mcp/README.md), its lock and its name servers, for one private client. It only reads.

**Public lookups adapter (development):** [App updates, web addresses and software packages](examples/public-lookups-mcp/README.md), for one private client. It needs no account.

**VPS operator CLI (development):** [One owner's command-line tool](tools/remote-service-cli/README.md) for checking services on the VPS and for guarded OpenCloud file changes. It is not a Mesh controller or a release.

**NetBird operator tools (development):** [Command-line tool](tools/netbird-cli/README.md) and [setup templates](deploy/netbird/README.md) for a self-hosted NetBird server. NetBird is third-party software. This is not a GoreeCloud VPN product.

**Start page tool (development):** [Command-line tool](tools/start-page/README.md) that keeps a short start page for AI assistants in step with longer rule files. It uses your own document client and holds no credentials.

**Competitor watch tool (development):** [Command-line tool](tools/competitor-watch/README.md) that checks every day what the competitors of each product released, and keeps ideas for later. It never builds or approves anything.

**Cloudflare Pages reader (development):** [Command-line tool](tools/cloudflare-pages/README.md) for checking one account's Pages projects, deployments and domains. It is read-only and cannot deploy or change anything.
