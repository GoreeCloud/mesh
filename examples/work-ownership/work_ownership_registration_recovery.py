#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-local, explicitly authorized recovery of an exact registration fence."""
import argparse
from contextlib import nullcontext
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import work_ownership_registration as reg

MAX_PENDING = 4096
SHA = re.compile(r"[0-9a-f]{64}")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        reg.require(key not in result, "invalid_pending_schema")
        result[key] = value
    return result


def _private(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1
            and 0 < info.st_size <= MAX_PENDING)


def _read(path):
    before = path.lstat()
    reg.require(_private(before), "insecure_pending_record")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        first = os.fstat(fd)
        reg.require(_private(first) and os.path.samestat(before, first), "pending_changed")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(MAX_PENDING + 1)
        last = os.fstat(fd)
        current = path.lstat()
        reg.require(_private(last) and _private(current)
                    and os.path.samestat(first, current)
                    and first.st_mtime_ns == last.st_mtime_ns == current.st_mtime_ns
                    and first.st_ctime_ns == last.st_ctime_ns == current.st_ctime_ns
                    and len(data) == first.st_size == last.st_size == current.st_size,
                    "pending_changed")
        return data, current
    finally:
        os.close(fd)


def _review(call, task_id, model):
    # Explicitly prevent every mutating remote method, even if a future helper
    # tries one. Reconstruct the exact request, never accept a caller body.
    def read(service, method, path, body=None):
        reg.require(method == "get" and body is None, "recovery_write_forbidden")
        return call(service, method, path)
    row = read("vikunja", "get", f"tasks/{task_id}")
    prefix = "Reference: " + model["reference"] + "\n"
    reg.require(isinstance(row, dict) and isinstance(row.get("description"), str)
                and row["description"].startswith(prefix), "task_readback_mismatch")
    priority = row.get("priority")
    req = reg.valid_request(model["project_id"], model["reference"], row.get("title"),
                            row["description"][len(prefix):], priority)
    digest = hashlib.sha256(json.dumps([req, priority], sort_keys=True).encode()).hexdigest()
    reg.require(hmac.compare_digest(digest, model["request_sha256"]), "pending_request_mismatch")
    reg.read_task(read, task_id, req, priority)
    def get(service, path):
        return read(service, "get", path)
    inventory = reg.collect_with_references(get, reg.WORKSPACE)
    reg.require(reg.existing_owner(inventory, req) == task_id, "postwrite_reference_conflict")
    reg.require(not any(r["service"] == "plane" and r["title"] == reg.normalized(req["title"])
                        for r in inventory["records"]), "postwrite_title_conflict")
    rest = {**inventory, "records": [r for r in inventory["records"] if not
            (r["service"] == "vikunja" and r["id"] == task_id)]}
    reg.admit(rest, req)
    # Re-read task and inventory to catch observed changes during review.
    reg.read_task(read, task_id, req, priority)
    second = reg.collect_with_references(get, reg.WORKSPACE)
    reg.require(reg.snapshot_key(inventory) == reg.snapshot_key(second), "inventory_changed")
    reg.require(reg.existing_owner(second, req) == task_id, "postwrite_reference_conflict")
    reg.read_task(read, task_id, req, priority)


def inspect_recovery(root, expected_sha256):
    """Classify local evidence without treating an archive as proof of recovery."""
    reg.require(isinstance(expected_sha256, str) and SHA.fullmatch(expected_sha256),
                "invalid_recovery_request")
    with reg.registration_lock(root):
        pending = reg.Pending(root)
        archive = root / ("task-registration.recovered." + expected_sha256 + ".json")
        def examine(path):
            try:
                raw, _ = _read(path)
            except FileNotFoundError:
                return False
            reg.require(hmac.compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256),
                        "recovery_evidence_mismatch")
            _decode(raw)
            return True
        marker = examine(pending.path)
        saved = examine(archive)
        state = {(True, False): "pending-only", (True, True): "pending-and-archive",
                 (False, True): "archive-only", (False, False): "neither"}[(marker, saved)]
        return {"status": state, "review_required": True, "remote_verified": False}


def _decode(data):
    model = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs)
    reg.require(isinstance(model, dict) and set(model) == {"version", "project_id", "reference", "request_sha256"}
                and type(model["version"]) is int and model["version"] == 1
                and reg.integer(model["project_id"]) and model["project_id"] > 0
                and isinstance(model["reference"], str) and reg.REF.fullmatch(model["reference"])
                and isinstance(model["request_sha256"], str) and SHA.fullmatch(model["request_sha256"]),
                "invalid_pending_schema")
    return model


def recover(call, root, task_id, expected_sha256, apply=False, *, retirement_authority=None):
    """Preview or retire only the exact reviewed fence; no remote writes."""
    reg.require(reg.integer(task_id) and task_id > 0 and isinstance(expected_sha256, str)
                and SHA.fullmatch(expected_sha256), "invalid_recovery_request")
    # No production writer-exclusion provider is enrolled. The CLI cannot
    # supply one; only a trusted host integration may inject this context.
    reg.require(not apply or callable(retirement_authority), "writer_exclusion_unqualified")
    binding = ("vikunja-registration-recovery", task_id, expected_sha256)
    with reg.registration_lock(root):
        scope = retirement_authority(binding) if apply else nullcontext(None)
        with scope as check:
            def verify_authority():
                reg.require(callable(check) and check(binding) is True, "writer_exclusion_unverified")
            if apply:
                verify_authority()
            pending = reg.Pending(root)
            reg.require(pending.present(), "pending_record_missing")
            data, info = _read(pending.path)
            reg.require(hmac.compare_digest(hashlib.sha256(data).hexdigest(), expected_sha256),
                        "pending_anchor_mismatch")
            model = _decode(data)
            _review(call, task_id, model)
            def unchanged():
                current, state = _read(pending.path)
                reg.require(current == data and os.path.samestat(info, state)
                            and info.st_ctime_ns == state.st_ctime_ns, "pending_changed")
            unchanged()
            archive = root / ("task-registration.recovered." + expected_sha256 + ".json")
            try:
                archive.lstat()
            except FileNotFoundError:
                pass
            else:
                # An interrupted retirement may have preserved the exact archive
                # while the active fence remains. Permit read-only review only.
                # Never resume retirement or overwrite the existing evidence.
                reg.require(not apply, "recovery_archive_exists")
                archived, _ = _read(archive)
                reg.require(hmac.compare_digest(archived, data),
                            "recovery_archive_mismatch")
                unchanged()
                return {"status": "interrupted_recovery_preview",
                        "task_id": task_id, "pending_review": True}
            if not apply:
                return {"status": "recovery_preview", "task_id": task_id, "pending_review": True}
            verify_authority()
            # Preserve exact original bytes before touching the active marker.
            fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            pending.sync_directory()
            reg.require(_read(archive)[0] == data, "recovery_archive_mismatch")
            unchanged()
            # A lost receipt or directory sync failure must be reviewed, never
            # blindly retried. The durable original remains in the archive.
            verify_authority()
            pending.finish()
            reg.require(not pending.present() and _read(archive)[0] == data, "recovery_outcome_uncertain")
            return {"status": "recovered", "task_id": task_id, "pending_review": False}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", type=int)
    parser.add_argument("--expected-pending-sha256", required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--apply", action="store_true")
    modes.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    try:
        root = Path.home() / ".config/goreecloud/vikunja-cli"
        if args.inspect:
            reg.require(args.task_id is None, "invalid_recovery_request")
            result = inspect_recovery(root, args.expected_pending_sha256)
        else:
            reg.require(reg.integer(args.task_id) and args.task_id > 0, "invalid_recovery_request")
            reg.require(not args.apply, "writer_exclusion_unqualified")
            result = recover(reg.live_client(reg.owner_client()), root, args.task_id,
                             args.expected_pending_sha256, args.apply)
        print(json.dumps(result, sort_keys=True))
        return 0
    except reg.Blocked as error:
        print(json.dumps({"status": "blocked", "reason": str(error)}), file=sys.stderr)
    except (OSError, ValueError, TypeError, UnicodeError, subprocess.TimeoutExpired, RecursionError):
        print(json.dumps({"status": "blocked", "reason": "recovery_review_required"}), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
