# Mesh Core — immutable capability registry experiment

Development-only Go library. No listener, network, credentials, persistence, executable owner connector or production admission. This is a narrow control-plane component; not an implementation of the Nexus wire protocol.

A trusted local host constructs a bounded immutable registry (at most 1,024 entries), with explicit instance and portable Nexus 0.2 identifier. Duplicate instance/identifier pairs and unsupported versions fail closed. Identical capability IDs in distinct instances remain separate. Instance selection must come from qualified host context, not caller authority. Discover returns only entries for the selected instance which the trusted host policy permits; nil, false, error and panic deny. The policy callback must itself be bounded, synchronous and concurrency-safe. The library does not authenticate a caller or bound a hostile or stalled callback; a positive result is discovery metadata, not an invocation grant. There are no URLs, secrets or business data in the index. Results are fresh sorted value copies.

The module is standard-library-only. Go 1.24.4 was the available local compatibility toolchain; this does not qualify it as a supported production release target. Local tests, vet, formatting and build ran on a disposable VPS workspace. Local race testing was blocked by an unavailable C compiler; the hosted fixture runs the race detector. No OS package installation or privilege change.

From examples/mesh-core-go run go test -mod=readonly -count=1 ./..., go vet -mod=readonly ./..., go test -race -mod=readonly -count=1 ./... (with a supported C compiler), go build -mod=readonly -trimpath ./.... No external Go dependencies or module downloads required.

Next gates: qualified source registration and version negotiation, trusted Identity and owner policy, cancellation/deadlines, independent worker isolation, portable contract interoperability, qualified current Go toolchain and release evidence. Do not promote this library into a production fabric.

## Bounded local manifest admission

A trusted host may now initialize this registry from an already opened local
reader using `ReadManifest`. The repository-local development format is:

```json
{"schema":"gc.mesh.local-registry.v1","entries":[{"instance":"example","id":"fixture.owner.status","version":"0.2"}]}
```

The input is at most 256 KiB and 1,024 entries; malformed UTF-8, unknown and
duplicate keys, trailing content, duplicate instance/capability pairs and
unsupported versions are rejected without returning partial state. The
registry still requires separate host discovery policy and execution policy.
The loader does not open files, connect to a network, persist state or accept
credentials or destinations. It cannot bound a blocking reader in time;
the trusted host owns input provenance, reader lifetime and deadlines.
This format is not a Nexus wire contract or actual owner registration.

The limits were 64 KiB and 128 entries until December 22, 2026. The
[Gateway proof](mesh-gateway-u0-proof.md) showed that a modest catalog already
holds 151 tools. The byte limit fits a full catalog of the longest valid
entries, and both limits are still checked before a registry is returned.
Older builds refuse a catalog that exceeds their limits, so upgrade readers
before writers.

## Deterministic local manifest encoding

`EncodeManifest` validates explicitly supplied descriptors through the same
registry constructor, then returns compact JSON sorted by instance and
capability ID. An empty input produces an empty array. Invalid descriptors,
duplicates and oversized catalogs return no bytes and a fixed manifest error.
The function does not mutate its input, expose an existing registry, open files,
perform I/O or grant discovery or execution authority. The host must separately
establish metadata provenance and policy. This is a local development format,
not a signature, general canonical JSON standard or Nexus wire representation.

Round-trip tests cover stable ordering, independent output buffers, empty and
maximum-sized catalogs, malformed metadata, and unchanged discovery behavior.

## Offline catalog comparison

CompareCatalogs validates two explicitly provided complete descriptor catalogs
using the immutable registry constructor. It returns sorted added, removed
and unchanged descriptors, with no partial result if either input is invalid.
An empty catalog is valid; omitted entries are reported as removals, not
automatically revoked. Different instances remain distinct. The supported
version is still 0.2; unsupported versions fail validation. The comparison
does not access a registry held by an executor, activate a catalog, persist
state, authenticate metadata provenance, or authorize any invocation.
Host-controlled review and qualified lifecycle policy remain necessary.

## Immutable local revision planning

NewCatalogRevision constructs a private immutable metadata snapshot, with
generation one and a SHA-256 digest of the deterministic local manifest.
PlanReplacement requires the exact generation and digest of the supplied
base snapshot. It validates the complete proposal and returns a successor
plus the catalog comparison, without changing the base. Reordered identical
content is a no-op; changed content advances the generation, and generation
overflow fails closed. Returning to earlier content does not reuse its
generation. Invalid or stale proposals return no partial result.

These identifiers are local correlation metadata, not signatures, grants,
or cross-host identities. Independent revision sequences can share IDs.
Planning does not perform compare-and-swap publication, serialize concurrent
writers, register capabilities, replace active executors, persist revisions,
or revoke authority. The host must separately qualify publication against
its actual current snapshot, recovery, provenance and owner authorization.
No production integration is implied.

## Publication and withdrawal

`NewCatalogPublication` holds the one current revision of a local catalog in
memory. `Publish` takes the expected generation and digest plus a complete
catalog, and replaces the current revision only if both still match. When
several writers share a base, one can change it and the others get
`ErrStaleRevision`. Invalid or stale proposals leave the catalog unchanged, and
identical content is a no-op.

An entry missing from the new catalog is withdrawn before `Publish` returns.
Executors created with `NewPublishedExecutor` or `NewPublishedWorkerExecutor`
then behave as follows:

- New calls for the entry return `unavailable`, the same result as for an entry
  that was never listed.
- Calls already admitted have their context canceled, and `Execute` returns
  `unavailable` if the entry was withdrawn before its final check. A call that
  passed that check just before publication may still return its result.
- Publishing equal metadata again starts a new listing. It does not revive calls
  admitted under the earlier one.
- Entries present in both revisions keep running without interruption.

`Publish` does not wait for callbacks. A callback that ignores cancellation
keeps its slot until it returns; call `Shutdown` to observe a drain.
`Discover` on a publication also omits entries withdrawn while the host policy
was running.

Executors created with `NewExecutor` or `NewWorkerExecutor` keep their fixed
registry and are not affected by any publication.

Withdrawal is host catalog control. It is not owner-side revocation, consent or
authentication, and `Publish` does not check who calls it. State is lost when
the process exits, so the host must re-establish a reviewed catalog and must not
compare generations across restarts. To roll back, publish the earlier content
against the current revision, which creates a new generation.

## Repeatable offline build qualification

Run `bash scripts/check-core-reproducibility.sh` from a reviewed Linux x86-64
Git checkout with Go available on PATH. The script uses the committed module
and sibling Python recovery trees, verifies tracked module, recovery and
license files have no local changes, and
builds the fixed Go test package twice in distinct temporary source trees
with independent caches, no module downloads and no cgo. It compares
the binary bytes, reports their SHA-256 and executes both test binaries.
Temporary build files are removed. The exact Go version and source revision
are part of the evidence; different toolchains are not expected to produce
identical binaries. This checks only a development fixture, not an installable
Mesh runtime, signature, SBOM, release or production authorization.
