# Mesh — Identity access-token check

Development only. `examples/mesh-identity-go` checks GoreeCloud Identity access tokens for Mesh. It follows the [service access-token profile](https://github.com/GoreeCloud/identity/blob/main/docs/SERVICE-ACCESS-TOKENS.md), which Identity owns and the founder approved on December 21, 2026. No real issuer, credential, caller or listener uses it.

A verified token says who is calling and what they asked for. It never grants a call: Mesh and the owning service still decide separately.

## Use

Identity's [shared Go module](https://github.com/GoreeCloud/identity/blob/main/integrations/oidc/accesstoken/README.md) performs every token check. Wardveil uses the same module. This package adds only what belongs to Mesh.

- `Connect` reads one issuer's metadata over HTTPS and returns a verifier for that issuer. The host supplies the issuer, Mesh's client ID, its private key, and the list of allowed clients with their type. None of it may come from a token. A shared secret is refused.
- `Verify` checks a token offline. A revoked token can still pass for up to 305 seconds, so use it only for low-impact reads.
- `VerifyOnline` also asks Identity whether the token is still live. Use it for writes, administration, and personal or family data. If Identity cannot answer, the call is refused.
- `Policy` turns a verifier into the Mesh decision of a [Mesh Core executor](mesh-core-execution-experiment.md). The executor runs it before the read and again before disclosure. With online checks, a token revoked during a read therefore hides the result.
- `WithToken` attaches the caller's token to a call. Nothing outside the package can read it back, so an owner fetch cannot forward it.
- `Forward` swaps that token at Identity for a short-lived one that only the owning service accepts. See [calling an owner for a caller](#calling-an-owner-for-a-caller).

## Behavior

- Signature checks and token parsing use `go-jose` v4.1.9, through the shared module. There is no other external dependency. This is a separate module, so Mesh Core still uses only the standard library.
- A token from another issuer is refused before any network request.
- Keys are cached for at most 300 seconds. An unknown key ID causes at most one refresh every 30 seconds. After a failed refresh there is a one-second pause. Expired keys are never used, even during an outage.
- Mesh proves who it is to Identity with [its own key](https://github.com/GoreeCloud/identity/blob/main/docs/SERVICE-ACCESS-TOKENS.md#signing-in-with-a-key), made on the machine that runs it. Each request carries a new proof that works once.
- Each caller's requests to Identity are limited to a burst of 60, then 20 each second. Mesh has at most 32 open at once. Beyond that, a call is refused at once with the reason `busy`. One protected read can need three requests.
- Requests to Identity ignore proxy settings and refuse redirects, untrusted certificates, answers over 64 KiB and answers that are not JSON.
- Refusals carry a fixed code and reason, never token or credential text.

## Protected owner read

`owner_read_test.go` joins this check to the [confined owner status read](mesh-core-execution-experiment.md#confined-owner-status-read). One read needs all of these, in order:

1. a valid Identity token with the exact scope, still live according to Identity;
2. Mesh's own decision for that caller and instance;
3. the owner's separate decision;
4. the owner's answer, fetched with Mesh's own credential and parsed by the confined worker;
5. steps 1 to 3 again, before the answer is disclosed.

The tests show that a refusal at steps 1 to 3 sends nothing to the owner, and that a token revoked or a capability withdrawn during the read hides the answer. The owner receives neither the token nor the caller's identity. CI repeats an allowed, an anonymous and a revoked read against the pinned Wardveil binary.

The executor returns the same `unavailable` for every refusal. A future listener must map the verifier's refusal to 401, 403 or 503 itself, as the profile requires.

## Calling an owner for a caller

`Forward` follows the profile's rules for [calling another service for a caller](https://github.com/GoreeCloud/identity/blob/main/docs/SERVICE-ACCESS-TOKENS.md#calling-another-service-for-a-caller), approved on December 22, 2026. The owner then sees who is asking and can decide for itself.

- It forwards read scopes only, and derives the owner from the scope: `wardveil.status.read` can only become a token for `wardveil-api`.
- It checks the caller's token first. A token that Mesh would refuse is never sent for exchange.
- It checks the answer before use: same caller, exactly one owner and one scope, no later expiry, and no refresh or ID token. Anything else is refused.
- It keeps nothing. Each owner read makes one new exchange, and fails if Identity is unavailable.

A token that was already exchanged can outlive the revocation of the original, so Mesh must check the original again before it discloses the answer. `Forward` therefore returns the token source together with the Mesh decision to use, and that decision always checks online.

`forward_test.go` runs whole reads against a stand-in owner that checks the exchanged token and refuses a caller by its own decision. Identity's fixture runs the same path with the real engine and the real Wardveil, which keeps its own list of callers.

## Tests

From `examples/mesh-identity-go`, run `go vet ./...` and `go test -race -count=1 ./...`. They use a disposable HTTPS stand-in for Identity. The detailed token, key, outage and exchange tests moved to the shared module with the code, and run in Identity's CI.

`cmd/check-service` is a test program for Identity's own engine fixture. It reads checks on standard input and accepts only that fixture's loopback issuer. Never deploy it.

With an owner configured, it also makes whole protected reads, with online checks and a list that allows each client one instance. The owner must be a plain `http://127.0.0.1` address with its own credential. With `forward` in place of that credential, the command sends an exchanged token instead. The command can hold a read after the owner has answered, so that the fixture can revoke the token at that moment.

## Trial program

`cmd/owner-read` is a small service for a private trial with made-up accounts. It answers one question for a signed-in caller: is Wardveil working? It is not a release, and it is not installed anywhere.

- It listens only on a private Unix socket and serves `GET /v1/wardveil/status` with an Identity access token.
- It answers `ready` or `degraded`. A refusal is 401 (sign in again), 403 (not allowed by Mesh or Wardveil) or 503 (something cannot be checked now).
- Its settings are a private JSON file. `key_file` holds Mesh's own key. A shared secret is refused. Wardveil must be on the same machine.
- Its log holds a time, a result and a fixed reason, never a name, account ID or token.
- Mesh's worker allows at most 16 reads a minute.

After a crash during a read, or a restart of the machine, the worker refuses new reads until its [recovery command](../examples/worker-recovery/LEDGER.md#orphan-reconciliation) shows that nothing is still running. A trial may run that command each time before the service starts. It has no force option, and if it refuses, reads stay blocked.

It is written in Go because Codi has no networking yet.

## Limits

- Passing here does not prove compatibility with the real engine. Identity's repository runs the token checks against a pinned Mesh revision. Identity's fixture runs the protected owner read in the same way, against the real engine and a pinned Wardveil process.
- The owner's decision in the protected read is a test switch. Wardveil checks only Mesh's status credential there. With `Forward`, it can decide about the caller itself.
- Tokens bound to one device or connection, and tokens that carry an actor claim, are refused rather than supported.
- No key has been made for a real Mesh. Someone who controls the account that runs Mesh could read its key file and sign in as Mesh.
- The request limits are a starting point, not measured from real use. They apply to each running Mesh separately.
- There is no audit record, and no GoreeShield or Wardveil decision.

This is one input to [issue #62](https://github.com/GoreeCloud/mesh/issues/62), which stays open. Roll back by reverting the change.
