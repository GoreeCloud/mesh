# Exact pending registration recovery candidate

This is the product-specific owner-local recovery path for the existing
Vikunja registration fence, not a generic UCLI write capability or the
separate experimental operation ledger. Reuses the installed workflow's
lock, request digest, exact task readback, cross-service collector and
admission checks. Mutation qualification is synthetic. Do not install or use
against live state without reviewed source and explicit owner approval.

    python3 -I -B work_ownership_registration_recovery.py --task-id ID --expected-pending-sha256 SHA256
    # --apply is deliberately unavailable until an approved writer-exclusion authority exists.

Use the independently reviewed exact pending journal digest, not the request
digest contained inside the journal. Keep it private; use the verified UCLI
file hash locally to obtain/check it. The command binds to the original
same-host 0700 owner directory and existing 0600 single-link marker.
Preview acquires the same registration lock, validates the digest/schema,
reconstructs the original request from the exact task readback, reuses
postwrite admission, checks two complete observed inventories and re-reads
the exact task. It does not change the pending journal. The remote adapter
allows GET only. A future qualified authority-bound apply repeats every check, exclusively saves the exact
original journal to a private digest-bound archive, fsyncs file and directory,
verifies exact backup readback, rechecks the active marker and only then
retires that marker under the same lock. No task or Plane mutation.

An existing archive, uncertain outcome, malformed marker, mismatch,
missing/changed task, conflict, unavailable service or occupied lock blocks.
After an interrupted attempt preserve the original and archive; inspect
both privately before any new authorization. No automatic cleanup, retry,
restore or dispatch. If the final directory sync fails, marker removal may
have occurred; the preserved archive is evidence, not permission to retry.
No proof of distributed writer exclusion: the lock governs cooperating
owner-local clients only. Before live use explicitly exclude other writers
and verify the same approved installed source, host, scope and private
storage. No remote interface, automatic recovery or deployment. Existing
ledger recovery remains distinct. UCLI-first workflow uses existing local
hash/validation tools; generic recovery capability must not bypass the
product-owned registration safety boundary.

## Interrupted recovery evidence inspection

    python3 -I -B work_ownership_registration_recovery.py --inspect --expected-pending-sha256 SHA256

This mode performs no remote call and does not clear, write or restore the
marker or archive. It acquires the cooperative lock (may create its
existing lock file if absent), validates both exact private evidence files
against the independently reviewed digest and reports only one local state:
pending-only, pending-and-archive, archive-only or neither. All states have
review_required=true and remote_verified=false. A changed, malformed,
linked or insecure marker/archive refuses. A later unrelated pending
operation is not interpreted as the earlier recovery's success. Missing
or matching local evidence is not authoritative remote reconciliation,
proof that a recovery completed or authorization to enable writes.

Four disposable Linux subprocess tests kill only the fixture process after
archive file fsync, archive directory fsync, pending unlink, and final
directory fsync. The parent checks exact private archive bytes, marker
presence/absence, inspection status and refusal of blind replay. These
tests do not simulate abrupt host power loss or distributed writers.
An archive-only result requires independent fresh task/ownership review
and explicit operational reconciliation; never automatically restore or
retire a marker based on inspection. Partial archive creation or mismatched
evidence requires manual review; do not overwrite it.

## Mandatory writer-exclusion gate

The standalone CLI refuses --apply before loading the owner client. Preview
and inspection remain available. The internal recovery function defaults to
refusal for apply, unless an explicitly enrolled trusted host integration
provides a writer-exclusion context bound to operation, task ID and exact
private pending digest. The context must remain active throughout review,
archive and marker retirement. Its check must return the boolean True at
entry, before archive creation and immediately before retirement. Refusal
after archive creation preserves the pending marker and the original archive.
No caller-provided assertion, environment flag or CLI option can enroll an
authority. The injected fictional authority is only used in synthetic tests;
no production authority, distributed lease, server-enforced writer exclusion
or operational apply qualification exists. An authority must independently
verify and hold exclusion of every writer and owner approval, not merely
return True based on local lock or two matching inventories. Do not use the
internal injection interface as a live workaround.

## Interrupted retirement review

When the active marker and exact private archived bytes both exist, a read-only recovery preview may now revalidate the actual task, inventory and exact matching archive. It returns interrupted_recovery_preview with pending_review=true. It never resumes retirement, clears the fence, creates or overwrites the archive, or grants writer exclusion. Apply continues to refuse a preexisting archive. A mismatched or unsafe archive blocks review.

## Writer-exclusion close-and-drain conformance fixture

The test-only `FixtureBarrier` models a single admission boundary for six
fictional writer classes: HTTP for each service, background jobs, internal
API, database and automation. It closes admission before draining already
admitted writers, issues a binding-specific check only after drain, holds
the boundary across exact recovery, and requires a separate explicit
resume step after a normal scope exit. Timeout or recovery failure remains
closed for review. Unknown classes and competing recovery scopes refuse.
The fixture is in-memory, not restart-safe, not an authorization service,
and its fictional resume check is not operational acceptance. No production
adapter or CLI enrollment is introduced.

A real provider must independently inventory all mutators, including internal
workers, scheduled jobs, web UI, APIs, direct database access, integrations,
and privileged administrative paths. Edge-only HTTP filtering is insufficient
unless independently proven to cover all writes. Required acceptance:
persistent fail-closed state across process/host restart; enforced admission
before each mutation; bounded drain of already admitted work; no new writers
between drain and retirement; verified exact operation/task/digest binding;
independently authorized recovery and release; safe read availability;
private evidence, rollback, and loss-of-authority handling. An interrupted or
ambiguous outcome remains closed until separately reconciled. Test on
disposable environments with synthetic data before any approved live
maintenance. Do not deploy this fixture, treat it as a real authority, or
substitute it for server-side exclusion. No real service calls occur in
these tests.

## Durable restart-failure conformance fixture

The separate test-only DurableFixture composes the existing close-and-drain
model with private atomic state replacement, file and directory fsync,
readback, and the existing cooperative lock in a disposable directory.
Explicit initialization requires a new directory; missing state is never
reinitialized. An open session is recorded before any admission; draining
is persisted before the in-memory drain starts. Frozen and review phases
remain closed. Only a normal, explicitly released and quiescent session
can return to ready. A new instance refuses any non-ready record; it
cannot recover, release, or silently reset interrupted state. A state
mismatch or failed sync poisons that instance. Tests exercise four actual
disposable process exits, missing/changed state, failed sync, drain
timeout, clean restart, and fictional exact recovery with explicit release.

This proves cooperative fixture behavior only. Process exit is not a
physical power-loss test; local atomic replacement is not tamper-proof
audit history, rollback protection, distributed fencing, or proof that
real writers obey the barrier. State readback does not prove filesystem
persistence under all hardware failures. No production adapter,
installation, operational acceptance, or live recovery authority exists.
No use of the fixture against live data is permitted.
