# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import work_ownership_registration as reg
import work_ownership_registration_recovery as recovery
from test_work_ownership_registration import Fake, request, task, fixture_authority


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pending = reg.Pending(self.root)
        self.fake = Fake()
        self.req = request()
        self.fake.tasks.append(task(8, 1, self.req["title"], self.req["reference"], self.req["description"], 3))
        self.pending.begin(self.req, 3)
        self.raw = self.pending.path.read_bytes()
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.archive = self.root / ("task-registration.recovered." + self.digest + ".json")

    def run_recovery(self, apply=False, task_id=8, digest=None):
        try:
            return recovery.recover(self.fake.call, self.root, task_id, self.digest if digest is None else digest, apply, retirement_authority=fixture_authority)
        finally:
            self.assertEqual(self.fake.writes, 0)

    def blocked(self, reason, **kwargs):
        with self.assertRaisesRegex(reg.Blocked, "^" + reason + "$"):
            self.run_recovery(**kwargs)
        self.assertEqual(self.pending.path.read_bytes(), self.raw)

    def test_preview_preserves_fence(self):
        self.assertEqual(self.run_recovery()["status"], "recovery_preview")
        self.assertEqual(self.pending.path.read_bytes(), self.raw)
        self.assertFalse(self.archive.exists())

    def test_apply_preserves_exact_archive(self):
        self.assertEqual(self.run_recovery(True)["status"], "recovered")
        self.assertFalse(self.pending.present())
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertEqual(self.archive.stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(reg.Blocked, "pending_record_missing"):
            self.run_recovery(True)
        self.assertEqual(self.archive.read_bytes(), self.raw)

    def test_wrong_anchor(self):
        self.blocked("pending_anchor_mismatch", digest="0" * 64, apply=True)
        self.assertFalse(self.archive.exists())

    def test_wrong_task(self):
        self.blocked("task_readback_mismatch", task_id=7, apply=True)

    def test_changed_task(self):
        self.fake.tasks[-1]["priority"] = 4
        self.blocked("pending_request_mismatch", apply=True)

    def test_done_task(self):
        self.fake.tasks[-1]["done"] = True
        self.blocked("created_task_readback_mismatch", apply=True)

    def test_cross_project_duplicate(self):
        self.fake.tasks.append(task(9, 2, ref=self.req["reference"]))
        self.blocked("reference_conflict", apply=True)

    def test_plane_reference(self):
        self.fake.plane[0].update(external_source="other", external_id=self.req["reference"])
        self.blocked("reference_owned_by_plane", apply=True)

    def test_outage(self):
        self.fake.fail_plane = True
        self.blocked("service_read_failed", apply=True)

    def test_changed_inventory(self):
        self.fake.change_second = True
        self.blocked("inventory_changed", apply=True)

    def test_lock_busy(self):
        with reg.registration_lock(self.root):
            self.blocked("registration_busy", apply=True)

    def test_archive_collision(self):
        self.archive.write_bytes(b"existing")
        self.blocked("recovery_archive_exists", apply=True)
        self.assertEqual(self.archive.read_bytes(), b"existing")

    def test_interrupted_archive_read_only_review(self):
        self.archive.write_bytes(self.raw)
        self.archive.chmod(0o600)
        self.assertEqual(self.run_recovery()["status"], "interrupted_recovery_preview")
        self.assertEqual(self.pending.path.read_bytes(), self.raw)
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.blocked("recovery_archive_exists", apply=True)

    def test_interrupted_archive_mismatch_refused(self):
        self.archive.write_bytes(b"unrelated")
        self.archive.chmod(0o600)
        self.blocked("recovery_archive_mismatch")
        self.assertEqual(self.archive.read_bytes(), b"unrelated")

    def test_backup_sync_failure_preserves_fence(self):
        with patch("work_ownership_registration_recovery.os.fsync", side_effect=OSError("fixture")):
            with self.assertRaises(OSError):
                self.run_recovery(True)
        self.assertEqual(self.pending.path.read_bytes(), self.raw)

    def test_final_sync_failure_retains_backup(self):
        with patch("work_ownership_registration_recovery.os.fsync", side_effect=[None, None, OSError("fixture")]):
            with self.assertRaises(OSError):
                self.run_recovery(True)
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertFalse(self.pending.present())

    def test_duplicate_keys_refused(self):
        self.pending.path.write_bytes(self.raw.replace(b'{"version": 1', b'{"version": 1, "version": 1'))
        digest = hashlib.sha256(self.pending.path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(reg.Blocked, "invalid_pending_schema"):
            self.run_recovery(True, digest=digest)
        self.assertTrue(self.pending.present())

    def test_unsafe_permissions(self):
        self.pending.path.chmod(0o644)
        self.blocked("insecure_pending_record", apply=True)


if __name__ == "__main__":
    unittest.main()
