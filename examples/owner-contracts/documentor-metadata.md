# Documentor metadata status — development owner contract

| Document control | Value |
| --- | --- |
| Internal document revision | rev.1 |
| External document version | 0.1.0-dev |
| Last edited | 2026-12-09T05:12:30Z |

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
| GoreeCloud UI | Undetermined | Assess applicable operator interface, accessibility and shared UI contract |
| GoreeCloud Mesh | Incomplete | Fixture and pinned owner smoke; actual scoped operational registration and admission |
| GoreeCloud Identity | Incomplete | Verified identity and grant enforcement, revocation |
| Open Sync | Undetermined | Assess application-state scope separately from document files and recovery snapshots |
| Wardveil | Incomplete | Actual security decisions, audit, monitoring and incident response |
| GoreeShield | Incomplete | Actual purpose, consent and retention enforcement |

MIPS gate BLOCKED. No Anchor eligibility or production readiness claim. Keep Mesh #62 and #34 open; UCLI #47 remains the owner implementation issue.
