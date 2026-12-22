# Mesh — Identity access-token check

Development only. `examples/mesh-identity-go` checks GoreeCloud Identity access tokens for Mesh. It follows the [service access-token profile](https://github.com/GoreeCloud/identity/blob/main/docs/SERVICE-ACCESS-TOKENS.md), which Identity owns and the founder approved on December 21, 2026. No real issuer, credential, caller or listener uses it.

A verified token says who is calling and what they asked for. It never grants a call: Mesh and the owning service still decide separately.

## Use

- `Connect` reads one issuer's metadata over HTTPS and returns a verifier for that issuer. The host supplies the issuer, Mesh's client ID, its introspection credential, and the list of allowed clients with their type. None of it may come from a token.
- `Verify` checks a token offline. A revoked token can still pass for up to 305 seconds, so use it only for low-impact reads.
- `VerifyOnline` also asks Identity whether the token is still live. Use it for writes, administration, and personal or family data. If Identity cannot answer, the call is refused.
- `Policy` turns a verifier into the Mesh decision of a [Mesh Core executor](mesh-core-execution-experiment.md). The executor runs it before the read and again before disclosure. With online checks, a token revoked during a read therefore hides the result.
- `WithToken` attaches the caller's token to a call. Nothing outside the package can read it back, so an owner fetch cannot forward it.

## Behavior

- Signature checks and token parsing use `go-jose` v4.1.9, the only external dependency. It is a separate module, so Mesh Core still uses only the standard library.
- A token from another issuer is refused before any network request.
- Keys are cached for at most 300 seconds. An unknown key ID causes at most one refresh every 30 seconds. After a failed refresh there is a one-second pause. Expired keys are never used, even during an outage.
- Requests to Identity ignore proxy settings and refuse redirects, untrusted certificates, answers over 64 KiB and answers that are not JSON.
- Refusals carry a fixed code and reason, never token or credential text.

## Tests

From `examples/mesh-identity-go`, run `go vet ./...` and `go test -race -count=1 ./...`. They use a disposable HTTPS stand-in for Identity.

`cmd/check-service` is a test program for Identity's own engine fixture. It reads checks on standard input and accepts only that fixture's loopback issuer. Never deploy it.

## Limits

- Passing here does not prove compatibility with the real engine. Identity's repository runs that test against a pinned Mesh revision.
- Tokens bound to one device or connection, and one service acting for a person, are refused rather than supported.
- Mesh's introspection credential is a shared secret in this experiment. Production needs a managed credential, preferably a signed client assertion.
- There is no rate limit on online checks, no audit record, and no GoreeShield or Wardveil decision.

This is one input to [issue #62](https://github.com/GoreeCloud/mesh/issues/62), which stays open. Roll back by reverting the change.
