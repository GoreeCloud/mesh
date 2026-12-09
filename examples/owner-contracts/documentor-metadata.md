# Documentor metadata status — development owner contract

| Document control | Value |
| --- | --- |
| Internal document revision | rev.5 |
| External document version | 0.1.0-dev |
| Last edited | 2026-12-09T05:44:00Z |

## Scope and registration

Capability `documentor.metadata.status`, owner Documentor, fixture operation `status.read`, synthetic sensitivity and prototype evidence. Pinned UCLI source [04200e76](https://github.com/GoreeCloud/UCLI-tools/tree/04200e76a8b652ee4d1cba7dcffb84b89ac58e7d), draft PR #49. The capability is instantiated in the existing synthetic harness, not registered in a deployed Mesh service. Only the fixed synthetic document is checked through opt-in stdio `document_check_metadata`. No client-selected path, digest, history, write arguments, contents or credentials. Result is state (ok/degraded) and observation time; malformed or contradictory response is unavailable. Structural validity is not provenance.

## Admission and qualification

Four independent fixture permits: Mesh, owner, privacy and security. Missing or non-boolean permits deny; late permits cannot start transport after timeout. No live Identity, GoreeShield or Wardveil integration is asserted. No remote listener, production connector, or automatic mutation. The injected transport is trusted fixture code; it is not a general execution boundary.

Run from reviewed source:

    node --test examples/owner-contracts/documentor-metadata.test.mjs
    node examples/owner-contracts/documentor-metadata-real.smoke.mjs /absolute/path/to/verified/UCLI-source

The opt-in smoke checks the exact owner commit and clean source, uses bounded subprocess I/O with a minimal environment, and writes only a disposable synthetic file. Run in a network-disabled sandbox. Six fixture tests and the actual pinned MCP smoke passed at code head 81e6fea8eea4290479181626bcd4213739f49e32. No production admission.

## Six-platform release disposition

| Platform | Disposition | Remaining evidence |
| --- | --- | --- |
| GoreeCloud UI | Incomplete | Passive fixture renderer consumes pinned shared feedback primitives; actual browser, accessible interaction and export qualification pending |
| GoreeCloud Mesh | Incomplete | Fixture and pinned owner smoke; actual scoped operational registration and admission |
| GoreeCloud Identity | Incomplete | Actual offline policy evaluator qualified; authenticated subject and trusted grants, operational revocation remain unverified |
| Open Sync | Not applicable to this fixture only | No persistent application-state or cross-device synchronization; future preference sync requires native admission; broader product assessment remains open |
| Wardveil | Incomplete | Native scoped gate qualified against fictional evidence; authoritative source, authenticated binding, monitoring and incident response remain open |
| GoreeShield | Incomplete | Native Choices synthetic purpose and offline checks qualified; authenticated subject binding, live withdrawal and retention enforcement remain open |

MIPS gate BLOCKED. No Anchor eligibility or production readiness claim. Keep Mesh #62 and #34 open; UCLI #47 remains the owner implementation issue.

## Source-owned Identity policy qualification

Identity main [a0362eab](https://github.com/GoreeCloud/identity/tree/a0362eab4c3aa4fa0e0e363479d268c9ef03fb20) provides a deny-by-default offline policy evaluator, not an authentication service. The exact clean source was built using Go 1.27.4, CGO disabled, GOTOOLCHAIN=local, GOPROXY=off and GOSUMDB=off inside a network-disabled sandbox. Build metadata confirmed vcs.revision and vcs.modified=false. The optional second smoke argument is the independently verified absolute path of that operator-built evaluator; never pass an untrusted executable or let an MCP client select it.

    node --test examples/owner-contracts/documentor-identity-policy.test.mjs examples/owner-contracts/documentor-metadata.test.mjs
    node examples/owner-contracts/documentor-metadata-real.smoke.mjs /absolute/path/to/verified/UCLI-source /absolute/path/to/verified/identity-binary

At code head 50d0cb5b852b5f4fc225c60457395af3155c03dd, eight targeted tests and the actual combined Identity/Documentor smoke passed inside the network-disabled cleared-environment sandbox. The trusted synthetic fixture supplies a fixed subject, resource, action and grants; the evaluator enforces explicit allow, deny precedence, inactive-subject denial and grant withdrawal; re-admission verified. Only canonical explicit allow is accepted. No real authentication, authorization endpoint, token, user consent or actual Wardveil verdict. Mesh, privacy and security permits remain synthetic. The synchronous local smoke is not an independently bounded production worker.

## Other source-owner gates

- GoreeShield protected main [0b3c930](https://github.com/GoreeCloud/goreeshield/tree/0b3c930e0e587e124dfa48ebb5a744b9d140d281) has no Choices implementation; #44 merged into the still-draft #41 branch, not protected main. No approved live privacy decision interface or withdrawal enforcement established.
- Wardveil [0c804e9](https://github.com/GoreeCloud/wardveil/tree/0c804e9961aabba554a0b3b55dcb335d7626ed46) scan admission is a development lease/limiter library, not a general authorization endpoint. Do not substitute health or scan cleanliness for permission.
- Open Sync [ecce299](https://github.com/GoreeCloud/open-sync/tree/ecce299f0f971dce9ed9050309c5ecd9e4f06efb) concerns application state; this fixture synchronizes neither account settings nor document data. Broader product assessment remains undetermined; do not sync snapshots or credentials by default.
- GC UI [3e7b713](https://github.com/GoreeCloud/gc-ui/tree/3e7b713f0dd8d0308dfaaae91b724f976db319d3) has a published web foundation and separate stabilization candidate. The headless fixture exposes no graphical UI; applicable Documentor operator/export interfaces still require separate assessment.

The MIPS gate remains BLOCKED. These source findings do not authorize production integration or establish global non-applicability.

## Source-owned GoreeShield Choices qualification

The distinct synthetic purpose `synthetic-documentor-metadata-status` (notice version 1) is declared in [GoreeShield draft PR #53](https://github.com/GoreeCloud/goreeshield/pull/53), exact source 52318efd6bdf07b0bbfad8cc43b82a49f426b876. This is stacked on draft #41, not protected main. Do not grant unrelated purposes as a substitute. The notice limits processing to synthetic aggregate compliance state and observation time, local fixture recipient, and no retained raw receipt, document content, path, digest or metadata value. The operator-built CLI was built offline in a network-disabled sandbox using Go 1.27.4 with exact VCS revision and vcs.modified=false. Native Choices and CLI package tests passed; gofmt and diff checks clean. Both hosted checks passed.

    node --test examples/owner-contracts/documentor-privacy-policy.test.mjs examples/owner-contracts/documentor-identity-policy.test.mjs examples/owner-contracts/documentor-metadata.test.mjs
    node examples/owner-contracts/documentor-metadata-real.smoke.mjs /absolute/path/to/verified/UCLI-source /absolute/path/to/verified/identity-binary /absolute/path/to/verified/goreeshield-binary

Only trusted, independently verified operator-built binaries; never permit client-selected executables or state paths. The smoke creates a new disposable private state directory, runs fixed native Choices check/grant/withdraw commands against it, and accepts only the exact native affirmative response with successful exit and empty stderr. Synthetic opt-ins are fixtures, not real consent. Ten targeted tests and combined actual-source smoke passed at code head ddc2493da76299f8c0fd22d78a4519ecc687f2c0, in network-disabled cleared-environment sandbox. Missing grant, unrelated purpose grant, withdrawal and unavailable state denied before document access; fresh grant, temporary unavailability recovery and readback were verified. The test never rewinds a withdrawn grant; temporary unavailability uses the same unmodified current synthetic state. The actual check preserves decision bytes, although the native store can create a local lock file. Private synthetic state is discarded after testing. No authenticated subject binding, atomic cross-service revocation, anti-rollback proof, remote privacy endpoint, live retention enforcement or production processing. The other gates (Mesh and Wardveil security) remain synthetic. MIPS gate remains BLOCKED.

## Source-owned Wardveil management admission qualification

[Wardveil draft PR #57](https://github.com/GoreeCloud/wardveil/pull/57), exact source ce615e99bc06801374eed74f4fcc7888ba898c43, is stacked on draft #52, not main. It reuses the native managementadmission gate for action documentor.metadata.status, resource documentor-metadata-status and schema wardveil.documentor-metadata-status.v1. Exact request binding, freshness, peer, private transport, threat, abuse and policy checks are mandatory. Focused native package tests passed, formatting/diff checks clean, Go 1.27.4 offline build verified VCS revision and vcs.modified=false; both hosted checks passed. The fixed fictional scenario executable is solely a development fixture, not a sensor, trusted producer, credential verifier or security service.

    node --test examples/owner-contracts/documentor-security-policy.test.mjs
    node examples/owner-contracts/documentor-metadata-real.smoke.mjs /absolute/path/to/verified/UCLI-source /absolute/path/to/verified/identity-binary /absolute/path/to/verified/goreeshield-binary /absolute/path/to/verified/wardveil-fixture-binary

Use only independently source-verified operator-built binaries in the network-disabled, cleared-environment sandbox. No client executable or scenario selection. Exact code head 5ba4b0bcce03ee1eac8756f3458fd9dfa4d29435: 320 Node tests and combined actual-source smoke passed. Hold, stale evidence, binding mismatch and unavailable source deny before document access. A simulated change to hold after the read but before projection suppresses the status; subsequent hold denies, fresh allow restores the fixture. The smoke rechecks the gate within its trusted fixture transport before returning a result; it does not implement production disclosure fencing. Each invocation creates fictional fresh evidence, not a real security assessment. Mesh permission, real peer binding, security evidence origin, live monitoring and atomic cross-service revocation remain unverified. No private document or actual consent processed, no production admission. MIPS gate BLOCKED.

## Open Sync and GC UI applicability — bounded fixture

Open Sync [ecce299](https://github.com/GoreeCloud/open-sync/tree/ecce299f0f971dce9ed9050309c5ecd9e4f06efb) is an experimental application-state synchronization and recovery protocol, not document storage. This fixed status-only fixture has no cloud account settings, persistent client state, enrollment, queue or synchronization API. Its transient result and visual projection are never queued or persisted; no Open Sync integration is necessary for this exact scope. This is not a waiver for Documentor as a product. The authoritative Open Sync requirement mandates native integration for any applicable cloud application-state sync, with voluntary enrollment, granular consent, revocation, offline operation and schema/conflict/recovery evidence. The following separation is required before any future feature is admitted:

| Data category | Disposition |
| --- | --- |
| Optional non-sensitive interface preferences | Future native Open Sync scope only after consent, schema, conflict and recovery review; no competing backend |
| Document body, revisions and snapshots | Document storage/recovery authority; do not copy into preference sync |
| Capability receipts and freshness observations | Transient status; do not persist or sync by default |
| Credentials, grants, consent and security evidence | Respective platform authorities; never replicate as ordinary preference records |
| Pending document mutation plans | Owner-local intent and recovery boundary; no automatic replay or migration to another device |

GC UI [3e7b713](https://github.com/GoreeCloud/gc-ui/tree/3e7b713f0dd8d0308dfaaae91b724f976db319d3) supplies native web createStatusIndicator and createAsyncFeedback primitives. The new passive renderer accepts only the exact synthetic Mesh result envelope for documentor.metadata.status, with prototype evidence. Fresh structural validity and degraded status use visible scoped text; denied, unavailable, timeout, invalid, unknown and stale outcomes replace any affirmative display. Extra fields, foreign capability, future observation, malformed timestamps and accessors do not disclose raw data. The five-second local display threshold is a fixture policy, not an authorization or security evidence lifetime. The caller owns fresh checks, DOM replacement, expiry scheduling and actual access control. The renderer never persists, syncs or fetches; no actions or invented progress. It does not confer permission or certify document provenance. Native shared component markup is verified with an actual pinned-source minimal DOM fixture, not browser rendering or assistive-technology certification.

    node --test examples/owner-contracts/documentor-status-view.test.mjs
    node examples/owner-contracts/documentor-status-ui-real.smoke.mjs /absolute/path/to/verified/gc-ui-source

Documentor's existing offline HTML export uses a local style profile and semantic headings/tables, escaped content, language and restrictive CSP. Full source-token provenance, real rendered theme/zoom/contrast and accessibility checks are separate product qualification work. UI source is independently verified and operator-selected; run only reviewed synthetic inputs in the network-disabled cleared-environment sandbox. No production graphical interface, sync enrollment, global non-applicability or MIPS admission. MIPS gate remains BLOCKED.
