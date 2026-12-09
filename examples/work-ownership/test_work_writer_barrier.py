# SPDX-License-Identifier: Apache-2.0
import hashlib
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import work_ownership_registration as reg
import work_ownership_registration_recovery as recovery
from test_work_ownership_registration import Fake, request, task
from work_writer_barrier_fixture import FixtureBarrier


class BarrierTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pending = reg.Pending(self.root)
        self.req = request()
        self.pending.begin(self.req, 3)
        self.raw = self.pending.path.read_bytes()
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.binding = ("vikunja-registration-recovery", 8, self.digest)
        self.archive = self.root / ("task-registration.recovered." + self.digest + ".json")
        self.fake = Fake()
        self.fake.tasks.append(task(8, 1, self.req["title"], self.req["reference"], self.req["description"], 3))
        self.barrier = FixtureBarrier()

    def denied(self, path):
        with self.assertRaisesRegex(reg.Blocked, "writers_frozen"):
            with self.barrier.writer(path):
                self.fail("writer admitted")

    def test_all_fixture_paths_frozen_during_actual_recovery(self):
        old = reg.Pending.finish
        def finish(pending):
            for path in self.barrier.paths:
                self.denied(path)
            return old(pending)
        with patch.object(reg.Pending, "finish", finish):
            result = recovery.recover(self.fake.call, self.root, 8, self.digest,
                                      True, retirement_authority=self.barrier.freeze)
        self.assertEqual(result["status"], "recovered")
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertFalse(self.pending.present())
        self.assertEqual(self.fake.writes, 0)
        for path in self.barrier.paths:
            self.denied(path)
        self.barrier.resume(self.binding)
        with self.barrier.writer("plane-http"):
            self.assertEqual(self.barrier.active, 1)

    def test_admitted_writer_drains_before_authority(self):
        admitted, release, entered = threading.Event(), threading.Event(), threading.Event()
        errors = []
        def writer():
            with self.barrier.writer("background"):
                admitted.set()
                release.wait(2)
        def freeze():
            try:
                with self.barrier.freeze(self.binding, budget=2) as check:
                    self.assertTrue(check(self.binding))
                    entered.set()
            except BaseException as exc:
                errors.append(exc)
        w = threading.Thread(target=writer)
        f = threading.Thread(target=freeze)
        w.start()
        try:
            self.assertTrue(admitted.wait(1))
            f.start()
            # Synchronize on the state rather than relying on a sleep race.
            with self.barrier.cv:
                self.assertTrue(self.barrier.cv.wait_for(
                    lambda: self.barrier.state == "draining", timeout=1))
            self.denied("internal-api")
            self.assertFalse(entered.is_set())
        finally:
            release.set()
            w.join(3)
            if f.ident is not None:
                f.join(3)
        self.assertFalse(w.is_alive())
        self.assertFalse(f.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(entered.is_set())

    def test_timeout_keeps_closed_and_preserves_pending(self):
        with self.barrier.writer("database"):
            with self.assertRaisesRegex(reg.Blocked, "writer_drain_timeout"):
                with self.barrier.freeze(self.binding, budget=0):
                    self.fail("authority issued")
        self.denied("vikunja-http")
        with self.assertRaisesRegex(reg.Blocked, "resume_not_qualified"):
            self.barrier.resume(self.binding)
        self.assertEqual(self.pending.path.read_bytes(), self.raw)
        self.assertFalse(self.archive.exists())

    def test_remote_failure_keeps_closed_and_preserves_pending(self):
        self.fake.fail_plane = True
        with self.assertRaisesRegex(reg.Blocked, "service_read_failed"):
            recovery.recover(self.fake.call, self.root, 8, self.digest, True,
                             retirement_authority=self.barrier.freeze)
        self.denied("automation")
        with self.assertRaisesRegex(reg.Blocked, "resume_not_qualified"):
            self.barrier.resume(self.binding)
        self.assertEqual(self.pending.path.read_bytes(), self.raw)
        self.assertFalse(self.archive.exists())

    def test_binding_scope_and_explicit_resume(self):
        with self.barrier.freeze(self.binding) as check:
            self.assertTrue(check(self.binding))
            self.assertFalse(check(("vikunja-registration-recovery", 9, self.digest)))
            with self.assertRaisesRegex(reg.Blocked, "barrier_already_closed"):
                with self.barrier.freeze(self.binding):
                    self.fail("nested authority")
            with self.assertRaisesRegex(reg.Blocked, "resume_not_qualified"):
                self.barrier.resume(self.binding)
        self.assertFalse(check(self.binding))
        with self.assertRaisesRegex(reg.Blocked, "resume_not_qualified"):
            self.barrier.resume(("vikunja-registration-recovery", 9, self.digest))
        self.denied("plane-http")

    def test_unknown_writer_refuses_even_when_open(self):
        with self.assertRaisesRegex(reg.Blocked, "unclassified_writer"):
            with self.barrier.writer("unknown"):
                self.fail("unknown path admitted")

if __name__ == "__main__":
    unittest.main()
