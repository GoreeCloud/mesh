# Artifact retention planning contract

| Document control | Value |
|---|---|
| Internal document revision | rev.2 |
| External document version | Not assigned — existing development contract |
| Last edited | 2026-12-11T02:25:23+00:00 |
| Status | Draft offline retention planning contract |

This offline development fixture models the owner's rolling maximum of three distinct canonical versions per repository/platform/artifact family. It is not a transfer service, a deployment, or authorization to delete files. No network calls or filesystem mutations occur in the planner.

`planRetention(input)` consumes schema 1, owner GoreeCloud, a supported platform, repository and family name, and an explicit list of required format/architecture slots. Supply a complete independently verified inventory of candidate builds, including relevant upstream releases and stored files. Each build has a unique ID, normalized version (major.minor.patch or canonical prerelease), explicit product-owned numeric build order, release/preview channel, metadataVerified, dependenciesClear, recoveryVerified and a list of files. Each file has a unique family-relative slot, repository-relative destination path prefixed by platform/repository, SHA-256, byte size, and state (stored-verified, available, or unverified). These flags are attestations from the caller, not independently authenticated by this pure function.

The planner chooses the three highest distinct versions in bounded SemVer precedence order; within each, prefers a published release over preview and uses verified order to select a build. Required slots must belong to the same build. It returns selectedVersions, keep, fetch, pruneCandidates and blocked reasons; no pruning is proposed when an inventory, dependency, recovery, ambiguity, required format, exclusive writer or upload gate fails. The planner does not infer versions from CI run IDs, timestamps or filename strings. Normalize product-specific version labels only with source-owned metadata; unsupported version schemes remain blocked. Separate genuinely distinct architectures or formats only when product policy permits; do not split channels to evade the cap.

A production owner adapter must authenticate inventory and version evidence, ensure a complete family/slot mapping across paths and repository aliases, prevent concurrent writers, verify each retained object's current bytes and stable ID, validate safe recovery and rollback dependencies, and re-evaluate immediately before applying exact locked deletions. Never use this output directly as a deletion command. Preserve published signed deliverables; do not mix debug ZIPs with release APKs as if they were one build. Unknown evidence and same-version diagnostic retention require owner review. Scope to the active artifact tree; no GitHub release or backup destruction.

Tests: `node --test examples/owner-contracts/artifact-retention.test.mjs`; covered by the existing npm test glob. Live upload, lock enforcement, provenance authentication, scheduler, and full MIPS integration are separate gates.

## Prerelease ordering

Accept canonical core versions and dot-separated ASCII prerelease identifiers (for example 0.1.0-alpha.11). Numeric identifiers sort numerically; nonnumeric identifiers use ASCII ordering; a release outranks its prereleases at equal core version. Bound core and numeric prerelease identifiers to nine digits, total version length to 128 characters and prerelease identifiers to 16. Reject leading-zero numeric aliases and build metadata; separately verified build IDs and order already represent build identity. No claim of unrestricted SemVer acceptance. The existing inventory, recovery, dependency, writer and stored-byte gates are unchanged. Reference https://semver.org/ (SemVer 2.0.0 precedence).

## Historical Android Access flat layout (read-only review)

The explicit reviewAndroidAccessFlatInventory adapter accepts exactly path, version, versionCode, full source commit, bytes and sha256 per row. The fixed Android/Android-Access-0.1.0-alpha.N-COMMIT-debug.apk layout must agree with separately supplied source metadata. Duplicate versions, aliases, extra fields, traversal and mismatches fail closed. The adapter uses logical repository-prefixed paths internally to reuse the existing planner, but returns the actual observed paths only in retainedReview. These are review references, not storage locators authorized for mutation. All provenance, inventory, recovery and exclusive-writer flags remain false; caller cannot override them. The adapter never returns pruning candidates or execution authority. It does not authenticate metadata, contact storage, infer complete inventory or qualify backup restoration. Production mapping and deletion require a separate verified owner adapter; do not use this review as a deletion list.
