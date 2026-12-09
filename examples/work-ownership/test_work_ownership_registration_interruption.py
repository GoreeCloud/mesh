# SPDX-License-Identifier: Apache-2.0
"""Actual process interruption on disposable registration fixtures only."""
import hashlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import work_ownership_registration as reg
import work_ownership_registration_recovery as recovery
from test_work_ownership_registration import Fake, request, task, fixture_authority


CHILD = """
import os, signal, sys
from pathlib import Path
sys.path.insert(0, sys.argv.pop(1))
import work_ownership_registration as reg
import work_ownership_registration_recovery as recovery
from test_work_ownership_registration import Fake, request, task, fixture_authority
root, digest, phase = sys.argv[1:]
fake = Fake()
req = request()
fake.tasks.append(task(8, 1, req['title'], req['reference'], req['description'], 3))
real_sync = os.fsync
real_unlink = Path.unlink
calls = 0
def sync(fd):
    global calls
    real_sync(fd)
    calls += 1
    if (phase == 'archive-file-sync' and calls == 1) or (phase == 'archive-dir-sync' and calls == 2) or (phase == 'retirement-dir-sync' and calls == 3):
        os.kill(os.getpid(), signal.SIGKILL)
def unlink(path, *args, **kwargs):
    real_unlink(path, *args, **kwargs)
    if phase == 'marker-unlink' and path.name == 'task-registration.pending.json':
        os.kill(os.getpid(), signal.SIGKILL)
os.fsync = sync
Path.unlink = unlink
recovery.recover(fake.call, Path(root), 8, digest, True, retirement_authority=fixture_authority)
raise SystemExit(99)
"""


class InterruptionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pending = reg.Pending(self.root)
        self.pending.begin(request(), 3)
        self.raw = self.pending.path.read_bytes()
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.archive = self.root / ("task-registration.recovered." + self.digest + ".json")

    def inspect(self):
        return recovery.inspect_recovery(self.root, self.digest)

    def test_pending_only(self):
        self.assertEqual(self.inspect(), {"status": "pending-only", "review_required": True, "remote_verified": False})
        self.assertFalse(self.archive.exists())

    def test_neither_not_success(self):
        self.pending.finish()
        self.assertEqual(self.inspect()["status"], "neither")
        self.assertTrue(self.inspect()["review_required"])

    def test_mismatched_archive_refused(self):
        self.archive.write_bytes(b"not the reviewed evidence")
        self.archive.chmod(0o600)
        with self.assertRaisesRegex(reg.Blocked, "recovery_evidence_mismatch"):
            self.inspect()
        self.assertEqual(self.pending.path.read_bytes(), self.raw)

    def test_symlink_archive_refused(self):
        self.archive.symlink_to(self.pending.path)
        with self.assertRaisesRegex(reg.Blocked, "insecure_pending_record"):
            self.inspect()

    def test_new_marker_refused_instead_of_assuming_recovery(self):
        self.archive.write_bytes(self.raw)
        self.archive.chmod(0o600)
        self.pending.finish()
        self.pending.begin(request(reference="EXEC-NEW"), 3)
        with self.assertRaisesRegex(reg.Blocked, "recovery_evidence_mismatch"):
            self.inspect()

    def test_lock_busy(self):
        with reg.registration_lock(self.root):
            with self.assertRaisesRegex(reg.Blocked, "registration_busy"):
                self.inspect()

    def interrupt(self, phase, state):
        result = subprocess.run([sys.executable, "-I", "-B", "-c", CHILD,
                                 str(Path(__file__).resolve().parent), str(self.root), self.digest, phase],
                                cwd=self.root, env={"HOME": str(self.root), "PATH": "/usr/bin:/bin"},
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertEqual(self.archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.archive.stat().st_nlink, 1)
        self.assertEqual(self.inspect()["status"], state)
        if state == "pending-and-archive":
            self.assertEqual(self.pending.path.read_bytes(), self.raw)
        else:
            self.assertFalse(self.pending.present())
        self.assertTrue(self.inspect()["review_required"])
        self.assertFalse(self.inspect()["remote_verified"])
        # Never automatically retry or replace the archive.
        fake = Fake()
        req = request()
        fake.tasks.append(task(8, 1, req["title"], req["reference"], req["description"], 3))
        with self.assertRaises(reg.Blocked):
            recovery.recover(fake.call, self.root, 8, self.digest, True, retirement_authority=fixture_authority)
        self.assertEqual(fake.writes, 0)
        self.assertEqual(self.archive.read_bytes(), self.raw)

    def test_after_archive_file_sync(self):
        self.interrupt("archive-file-sync", "pending-and-archive")

    def test_after_archive_directory_sync(self):
        self.interrupt("archive-dir-sync", "pending-and-archive")

    def test_after_pending_unlink(self):
        self.interrupt("marker-unlink", "archive-only")

    def test_after_final_directory_sync(self):
        self.interrupt("retirement-dir-sync", "archive-only")


if __name__ == "__main__":
    unittest.main()
