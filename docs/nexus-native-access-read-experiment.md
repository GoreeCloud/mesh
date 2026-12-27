# Nexus Native Access — direct mutual-TLS read experiment 0.3

Status: experimental development profile, not an approved Identity contract, production service or stable wire standard.

This isolated profile extends the 0.2 capability identifier and response conventions, without changing legacy endpoints or Identity's approved bearer-token verifier. Reference baseline: Mesh main 5ab83718cb5318fc73776d073b897dd7db4c6761; Identity service-access-token contract at 76feca21d175428b12c20b92737c52ea439e6a53. Identity explicitly rejects cnf/act/may_act in its current token profile; this experiment does not send or accept those tokens.

## Protocol boundary
- Direct HTTPS on ephemeral IPv4 loopback, TLS 1.3 mutual authentication, one configured test CA. Client verifies server name and certificate. Client certificate verification establishes possession of the corresponding private key; no new crypto or signed message format.
- GET /nexus/0.3/capabilities and GET /nexus/0.3/capabilities/fixture.alpha.status.read. No body, query, redirect, forwarding, mutation, arbitrary endpoint, delegation, bearer token or caller-supplied identity. No fallback to 0.2.
- Owner resolves exact enrolled certificate fingerprint to one synthetic principal (issuer, subject, owner). A separate fixture grant names that principal, fingerprint, owner audience, exact capability, read effect, validity interval and revocation flag. Certificate validation alone is insufficient. Owner evaluates current grant on each request; grant reference is not a transferable credential. Missing/denied/unknown return identical 404. Unavailable grant authority returns 503. Authenticated discovery without permission returns an empty catalog.
- Fixed synthetic status projection only. Grant expiry is exclusive; no cached/offline access. No identity claims from headers, no third-party tokens. No durable replay/receipt guarantee; reads are side-effect-free. TLS 0-RTT is not enabled. Future writes require separate idempotency, replay and exact-action approval profile.

## Limits and non-goals
Certificate fingerprint is a deliberately narrow fixture binding, not a production identity or rotation design. Test keys are generated temporarily by OpenSSL and never committed. No live Identity, Keyring, SPIFFE issuance, CA rotation, online revocation of certificates, privacy data, persistent grant storage, Mesh routing, agent delegation, receipts or six-MIPS qualification. Revocation is a fixture policy change, not a distributed latency measurement. Current Codi networking gap is tracked by existing Mesh work; JavaScript test fixture is temporary, not production language selection.

## Conformance
Run node --test examples/nexus-native-access/read.test.mjs (Node 24 and OpenSSL). Positive mutual-TLS read/discovery; denied unregistered CA-valid peer, wrong grant key/owner/audience/subject/effect, expired/revoked grant, missing grant, owner outage; malformed path and bearer/header spoof denied; missing and untrusted certificate handshake failure. Tests must close listener and remove temporary certificates. No deploy or release.

## Independent client and strict grant boundary

The Python 3 standard-library HTTPS client uses certificate and actual IP verification, TLS 1.3 only, bounded reads, duplicate JSON key rejection, and exact response checks. The Node test drives it through allowed, revoked, unavailable and restored grant states. It is an independent client, not a second server or independent reviewer. No additional packages are required.

The owner fixture now accepts only an exact inert enrollment record and an exact inert grant record. Fields are own enumerable data properties, no accessors, inherited properties, extra keys, symbols, promises or coercion. Identifiers are bounded ASCII, fingerprint is canonical SHA-256 certificate fingerprint text, timestamps are safe nonnegative integer milliseconds with expires > notBefore. A missing grant (null), nonmatching well-formed grant or revoked/expired grant denies access; unavailable, malformed or throwing provider or invalid clock returns 503. Trusted fixture provider is an in-process test dependency, not a hostile-code sandbox or authenticated grant issuer. Duplicate Host headers, upgrade and CONNECT are rejected. No authority from caller headers. Current production token contract remains untouched.

## Strict certificate fixture

Hosted Python 3.14 rejected the original fixture CA for missing keyUsage. Generate explicit critical CA basicConstraints and signing usage, leaf basicConstraints and digitalSignature usage, subject and authority key identifiers, and role-specific extended usage. Verify each generated chain with OpenSSL -x509_strict and its role before starting the listener. Python explicitly enables VERIFY_X509_STRICT, including on older interpreters. Do not disable certificate or hostname verification to accommodate a test fixture.
