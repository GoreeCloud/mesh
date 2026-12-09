# SPDX-License-Identifier: Apache-2.0
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import work_ownership_registration as reg
import work_ownership_registration_recovery as recovery
from test_work_ownership_registration import Fake, request, task
from work_writer_barrier_durable_fixture import DurableFixture


class DurableTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "barrier"
        DurableFixture.initialize(self.root)
        self.binding = ("vikunja-registration-recovery", 8, "a" * 64)

    def blocked_restart(self):
        with self.assertRaisesRegex(reg.Blocked, "barrier_restart_review_required"):
            with DurableFixture(self.root).session():
                self.fail("restart admitted")

    def test_clean_session_restarts(self):
        for _ in range(2):
            with DurableFixture(self.root).session() as barrier:
                with barrier.writer("automation"):
                    pass

    def test_normal_review_without_release_stays_closed(self):
        with DurableFixture(self.root).session() as barrier:
            with barrier.freeze(self.binding) as check:
                self.assertTrue(check(self.binding))
        self.blocked_restart()

    def test_recovery_and_explicit_release_then_restart(self):
        pending_root = self.root.parent / "pending"
        pending_root.mkdir(mode=0o700)
        pending = reg.Pending(pending_root)
        req = request()
        pending.begin(req, 3)
        raw = pending.path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        binding = ("vikunja-registration-recovery", 8, digest)
        fake = Fake()
        fake.tasks.append(task(8, 1, req["title"], req["reference"], req["description"], 3))
        with DurableFixture(self.root).session() as barrier:
            result = recovery.recover(fake.call, pending_root, 8, digest, True,
                                      retirement_authority=barrier.freeze)
            self.assertEqual(result["status"], "recovered")
            self.assertFalse(pending.present())
            self.assertEqual((pending_root / ("task-registration.recovered." + digest + ".json")).read_bytes(), raw)
            self.assertEqual(fake.writes, 0)
            barrier.resume(binding)
        with DurableFixture(self.root).session() as barrier:
            with barrier.writer("plane-http"):
                pass

    def test_changed_evidence_refuses_authority(self):
        with self.assertRaisesRegex(reg.Blocked, "barrier_state_mismatch"):
            with DurableFixture(self.root).session() as barrier:
                with barrier.freeze(self.binding) as check:
                    barrier.path.write_bytes(b"changed")
                    check(self.binding)
        self.blocked_restart()

    def test_missing_record_never_reinitialized(self):
        (self.root / "barrier.json").unlink()
        with self.assertRaises(FileNotFoundError):
            with DurableFixture(self.root).session():
                self.fail("missing evidence admitted")
        self.assertFalse((self.root / "barrier.json").exists())

    def test_failed_sync_denies_writer_and_restart(self):
        with DurableFixture(self.root).session() as barrier:
            with patch.object(reg.Pending, "sync_directory", side_effect=OSError("fixture")):
                with self.assertRaises(OSError):
                    with barrier.freeze(self.binding):
                        self.fail("authority issued")
            with self.assertRaises(reg.Blocked):
                with barrier.writer("automation"):
                    self.fail("writer admitted")
        self.blocked_restart()

    def test_drain_timeout_stays_closed(self):
        with DurableFixture(self.root).session() as barrier:
            with barrier.writer("database"):
                with self.assertRaisesRegex(reg.Blocked, "writer_drain_timeout"):
                    with barrier.freeze(self.binding, budget=0):
                        self.fail("authority issued")
        self.blocked_restart()

    def test_real_fixture_process_exit_at_four_phases(self):
        # Only disposable child processes are terminated. No service calls.
        source = Path(__file__).resolve().parent
        script = """import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from work_writer_barrier_durable_fixture import DurableFixture
root=Path(sys.argv[2]); phase=sys.argv[3]
b=DurableFixture(root); binding=('vikunja-registration-recovery',8,'a'*64)
original=b._save
def save(p,v):
    original(p,v)
    if p==phase: os._exit(73)
b._save=save
with b.session():
    with b.freeze(binding): pass
"""
        for phase in ("session-open", "draining", "frozen", "review"):
            with self.subTest(phase=phase):
                root = self.root.parent / phase
                DurableFixture.initialize(root)
                result = subprocess.run([sys.executable, "-I", "-B", "-c", script,
                                         str(source), str(root), phase],
                                        capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 73, result.stderr)
                self.assertIn(phase.encode(), (root / "barrier.json").read_bytes())
                with self.assertRaisesRegex(reg.Blocked, "barrier_restart_review_required"):
                    with DurableFixture(root).session():
                        self.fail("interrupted session reopened")

if __name__ == "__main__":
    unittest.main()
