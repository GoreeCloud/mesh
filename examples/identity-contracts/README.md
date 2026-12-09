# Identity-verified synthetic Mesh status read — isolated acceptance

**November 27, 2026 — Standalone Identity source is unavailable. The former source-pinned workflow was removed; the local injected-verifier regressions do not prove a live Identity authorization path. Identity remains a required MIPS responsibility.**

**Status:** Development-only source-integrity and authorization contract. **Not** a deployed GoreeCloud Identity connector, live Keycloak integration, real Wardveil user access, remote JWT verification service, or production authorization.

The former isolated Identity contract workflow checks out the authorized GoreeCloud Identity source at immutable commit `a2bcc8e972b794738152711bcfc32a5e68222e4f`. Before running, it verifies the source identity and Git blobs of the actual `ResourceAuthorizer`, token verifier, policy implementation and the `PyJWT[crypto]==2.15.1` dependency declaration. It runs the original Identity Python verifier, not a reimplemented JWT decoder. Python cryptography is Identity's existing third-party development dependency; a complete supply-chain audit and license approval are **not** claimed.

This refreshed source pin includes Identity's strict runtime-typed policy principal validation. The isolated fixture still tests the signed-token authorization boundary against the actual Identity resource authorizer; the distinct negative type-confusion cases are tested in the Identity repository's `test_policy.py`. It does **not** implement a deployed cross-product authorization service.

A disposable 2048-bit RSA signing key and corresponding test public JWK are generated in memory solely for this hosted CI experiment. Test-only signed access JWTs exercise valid issuer, audience, authorized client, signed tenant, required scope, explicit role, explicit deny override, expiry, token class, signature algorithm and unknown signer. No actual Keycloak user, issuer network, production signing material or real customer tenant is used.

The [synthetic reader gate](identity-verified-reader.mjs) accepts exactly one opaque bearer; the caller cannot provide the tenant, resource, action, actor, authorization result, signing key, URL or policy. It requires a separately **trusted injected verifier** to return the literal Boolean `true` on every request for the fixed `synthetic-family / wardveil.status / read` scope, and then invokes the existing Mesh synthetic harness with a fixed diagnostic actor. Even an Identity allow cannot bypass the independent Mesh or owner permit. Any missing, malformed, wrong-tenant, expired or unauthorized token fails closed as `denied` before an owner read. A bounded verifier timeout and in-flight admission limit reject stalled validation, holding capacity until an actual verifier settles; they are not hard process cancellation or production worker supervision.

A trusted hosting transport may optionally pass `{ signal: AbortSignal }` as the **second** `reader.read({ bearer }, { signal })` argument. A pre-cancelled or disconnected caller fails closed; cancellation during Identity verification or an owner read suppresses a late successful response. The verifier's admission slot remains occupied until the underlying verification actually settles, including when a trusted verifier ignores cancellation. Context getters, forged signals and extra caller-supplied fields are rejected without executing getters. The primary bearer request still accepts **only** the opaque token; no tenant/policy/actor override is exposed. Default dependency-free `npm test` covers these cancellation semantics with fixed synthetic verifiers. This is not a network disconnect handler, revocation check, worker isolation, or an operational Identity session contract.

The fixture verifier's public JWK is supplied by the **trusted test harness**. **Never** accept caller-supplied JWKS or verifier callbacks in a real product. A production consumer must pin GoreeCloud Identity's issuer and trust roots, use supported JWKS cache and secure transport, enforce tenant/resource ownership at the source, implement short-lived token and session revocation, protect credentials and apply GoreeShield privacy/consent where applicable. The test does not bind an actual Identity-verified user to a Wardveil Go status request; Wardveil still uses a separate static status-only development bearer.

The historical [source-dependent Node tests](identity-verified-reader.test.mjs) require the unavailable pinned authorized Python source checkout and are not run by default `npm test`. The six source-independent verifier admission, owner admission and shared rate-limit tests are explicitly included in default `npm test` and its required fixture CI check. They use synthetic callbacks, not a live Identity verifier or tenant. Results are not automatically a Stable release or deployment authorization.

## November 10, 2026 — shared Identity-verifier admission

The experimental `identity-verified-reader.mjs` adds an **eight-verifier concurrent budget shared by every reader instance within the same Node.js module process**, in addition to the existing per-reader `maxConcurrent` bound. Each verifier admission is charged before invoking the separately trusted verifier; an over-capacity call returns the same fixed denied result without invoking the verifier or owner. An admitted slot stays charged after caller cancellation/timeout until the underlying verification promise actually resolves or rejects, preventing caller-timeout churn from bypassing authorization admission.

The synthetic tests run nine separately constructed readers, verify only eight trusted verifier callbacks start, then confirm subsequent work resumes after all eight settle. A second test verifies that timed-out yet unresponsive verifiers retain every shared lease until actual settlement. These are **development acceptance fixtures**, not an operating-system-wide concurrency cap, remote Identity service quota, durable tenant policy, production credential verifier, or a deployed GoreeCloud Mesh integration. Distinct Node.js processes do not share this budget.

## November 10, 2026 — shared verification-start budget

In addition to the eight **concurrent** Identity verifier operations already enforced across reader instances, the fixed-scope synthetic Identity reader now admits no more than **64 attempted verifier starts per rolling 60 seconds within one Node module process**. It charges attempted starts before invoking the separately trusted callback; a failed, throwing, canceled or timeout decision counts, while malformed credentials and calls denied for insufficient concurrency capacity do not invoke the verifier. A fresh reader cannot evade the shared budget. An independent synthetic test drives 64 denied verifier attempts and proves subsequent newly instantiated readers cannot call Identity. This in-memory limiter is not durable across restarts or processes, a production distributed rate limiter, a tenant-authenticated policy source or deployed Mesh service; GoreeShield privacy consent and Wardveil security remain separate responsibilities.

## November 10, 2026 — shared unsettled owner-read admission

In the development-only Identity-gated fixture reader, verification and source operations now have independent shared admission caps: eight simultaneous verifier promises and eight unsettled Mesh harness `read` promises across all reader instances in one Node module process. After Identity returns true, an owner read must reserve a shared slot before calling the harness. A caller abort or timeout returns denied but does not free that slot until the **harness read promise** actually settles. New deterministic synthetic tests show the ninth reader refuses to invoke the source while eight reads are pending and demonstrate recovery after source promises settle. If a harness internally resolves while a deeper child remains active, that deeper child still requires its own supervisor/lease; this is not an OS-wide or tenant-scoped production sandbox. GoreeShield governs privacy, Wardveil governs cybersecurity, and Mesh coordinates access under their controls.

## Documentor fixed-scope consumer — December 2, 2026

The Documentor metadata fixture reuses the existing private Identity reader
implementation via a separately named, fixed-scope constructor,
createDocumentorIdentityFixtureReader. Its synthetic tenant is
synthetic-family, resource documentor.formats, action read, and its fixed
Mesh capability is documentor.formats. Callers can only present the opaque
synthetic bearer; no tenant, actor, resource, action, verifier or scope
override is accepted. The diagnostic actor is not an authenticated subject.
The existing Wardveil binding is preserved. Both constructors share the
same process-local verifier/start/owner admission budgets.

Six source-independent tests exercise exact scope binding, no bearer
forwarding to the owner, literal-true verification, independent Mesh and
owner grants, rechecking revoked Identity on subsequent requests,
caller override/getter denial, cancellation, and cross-consumer admission.
Mesh and owner permits are independently rechecked by the harness before
result publication. Identity is verified at request admission, not
continuously; real revocation and signed actor binding remain unresolved.

Authentik owner-local authenticated-service-account verification passed,
but this does not establish a resource-bound access token, a trusted
normalized introspection result, or an approved GoreeCloud Identity
contract. Standalone Identity repository lookup still returns 404.
The frozen Documentor v0.25 release and its existing non-networked
IdentityGate candidate remain unchanged. No real bearer, credential,
issuer, private document, authentication configuration or live endpoint is
used by these synthetic tests. This is not MIPS acceptance.
