# Exact pending registration recovery candidate

This is the product-specific owner-local recovery path for the existing
Vikunja registration fence, not a generic UCLI write capability or the
separate experimental operation ledger. Reuses the installed workflow's
lock, request digest, exact task readback, cross-service collector and
admission checks. All qualification is synthetic. Do not install or use
against live state without reviewed source and explicit owner approval.

    python3 -I -B work_ownership_registration_recovery.py --task-id ID --expected-pending-sha256 SHA256
    python3 -I -B work_ownership_registration_recovery.py --task-id ID --expected-pending-sha256 SHA256 --apply

Use the independently reviewed exact pending journal digest, not the request
digest contained inside the journal. Keep it private; use the verified UCLI
file hash locally to obtain/check it. The command binds to the original
same-host 0700 owner directory and existing 0600 single-link marker.
Preview acquires the same registration lock, validates the digest/schema,
reconstructs the original request from the exact task readback, reuses
postwrite admission, checks two complete observed inventories and re-reads
the exact task. It does not change the pending journal. The remote adapter
allows GET only. Apply repeats every check, exclusively saves the exact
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
