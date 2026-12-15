# GoreeCloud Mesh — Repository Engineering Guidance

| Document control | Value |
| --- | --- |
| Authority | GoreeCloud project maintainer |
| Scope | This repository and its descendants |
| Status | Repository-scoped engineering guidance |
| Internal document revision | rev.3 |
| External document version | 0.1.0 (initial documentation edition) |
| Last edited | 2026-12-15T00:07:04+00:00 |

## Purpose and boundaries
Mesh coordinates integration, capability discovery, routing and orchestration. Owner services independently authorize and own domain state. Relay owns event delivery; Nexus API and Nexus Agent Protocol define portable capability and agent contracts; Open Sync owns eligible cloud application state. Identity, Wardveil, GoreeShield and GC UI retain distinct responsibilities. Current code is a nonproduction fixture, not a deployed fabric or secure sandbox.

## Safe development
Use isolated branches, check the exact main and existing PRs/issues, preserve required checks and obtain review. No real household data, credentials, unrestricted shell or public listener in fixtures. Treat external and model-supplied content as untrusted. Keep explicit denial, bounded inputs and concurrency, abort/timeout, child CLOSE, source trust, recovery and redacted diagnostics. Do not equate missing owner source, passing mocks, a fingerprint or successful transport with authorization. Never weaken CI to hide missing sources.

## Commands and evidence
- Node 24: `npm test` (synthetic, owner-contract and Identity fixture suites).
- Python 3: `python3 -B -m unittest discover -s examples/worker-recovery -v`.
- `git diff --check` and exact-head hosted required checks: fixture, workflow-source-allowlist, wardveil-go-contract, cli-adm-go-contract. Confirm current branch protection rather than assuming this list immutable.
- If a protected main push has no recorded CI runs, verify the exact Git revision and query its runs and checks. The three existing required-check workflows support manual dispatch on the reviewed `main` ref; verify each resulting run actually targets that SHA. Do not treat a newer revision or identical tree as historical exact-revision hosted evidence.
- Inspect `.github/workflows/` and `docs/stability-gates.md` for source pins and verification limitations. Use disposable data and documented source-owned contracts; keep local and hosted evidence separate.

## Definition of done
Report reproduced symptom, root cause, smallest coherent correction, negative and positive regression tests, exact revision, risks and rollback. Maintain owning docs and issue/PR links. Do not merge without applicable review and protected checks; production and Anchor acceptance require all applicable six-MIPS and other qualification gates. Keep private governing documentation and work records out of public source; canonical docs remain in OpenCloud and actionable work in its Task Projects Markdown directory until GoreeCloud Work reaches Candidate and verified handoff. Do not invoke historical task-provider adapters, import former service data, or treat a planned Work adapter as authorized. No secrets or owner-specific private endpoints. Public source authority: [GoreeCloud/mesh](https://github.com/GoreeCloud/mesh).
