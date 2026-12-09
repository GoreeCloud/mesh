# SPDX-License-Identifier: Apache-2.0
"""Fictional authority only: no live writer-exclusion provider exists."""
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import work_ownership_registration as reg
import work_ownership_registration_recovery as recovery
from test_work_ownership_registration import Fake, request, task


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pending = reg.Pending(self.root)
        self.req = request()
        self.pending.begin(self.req, 3)
        self.raw = self.pending.path.read_bytes()
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.archive = self.root / ("task-registration.recovered." + self.digest + ".json")
        self.fake = Fake()
        self.fake.tasks.append(task(8, 1, self.req["title"], self.req["reference"], self.req["description"], 3))

    def run_apply(self, authority=None):
        return recovery.recover(self.fake.call, self.root, 8, self.digest, True,
                                retirement_authority=authority)

    def test_default_refuses_before_remote_or_local_change(self):
        with patch.object(self.fake, "call", side_effect=AssertionError("remote call")):
            with self.assertRaisesRegex(reg.Blocked, "^writer_exclusion_unqualified$"):
                self.run_apply()
        self.assertEqual(self.pending.path.read_bytes(), self.raw)
        self.assertFalse(self.archive.exists())

    def test_denied_authority_refuses(self):
        @contextmanager
        def authority(binding):
            yield lambda checked: False
        with self.assertRaisesRegex(reg.Blocked, "^writer_exclusion_unverified$"):
            self.run_apply(authority)
        self.assertEqual(self.pending.path.read_bytes(), self.raw)
        self.assertFalse(self.archive.exists())
        self.assertEqual(self.fake.writes, 0)

    def test_truthy_non_boolean_not_approval(self):
        @contextmanager
        def authority(binding):
            yield lambda checked: "yes"
        with self.assertRaisesRegex(reg.Blocked, "^writer_exclusion_unverified$"):
            self.run_apply(authority)
        self.assertFalse(self.archive.exists())

    def test_expired_authority_after_archive_preserves_marker(self):
        checks = []
        @contextmanager
        def authority(binding):
            def check(checked):
                self.assertEqual(binding, checked)
                checks.append(checked)
                return len(checks) < 3
            yield check
        with self.assertRaisesRegex(reg.Blocked, "^writer_exclusion_unverified$"):
            self.run_apply(authority)
        self.assertEqual(len(checks), 3)
        self.assertEqual(self.pending.path.read_bytes(), self.raw)
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertEqual(self.fake.writes, 0)

    def test_binding_and_scope_held_through_retirement(self):
        active = []
        original = reg.Pending.finish
        @contextmanager
        def authority(binding):
            self.assertEqual(binding, ("vikunja-registration-recovery", 8, self.digest))
            active.append(True)
            try:
                yield lambda checked: checked == binding and bool(active)
            finally:
                active.pop()
        def finish(pending):
            self.assertTrue(active)
            return original(pending)
        with patch.object(reg.Pending, "finish", finish):
            self.assertEqual(self.run_apply(authority)["status"], "recovered")
        self.assertEqual(active, [])
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertFalse(self.pending.present())

    def test_cli_apply_has_no_authority_enrollment_path(self):
        argv = ["recovery", "--task-id", "8", "--expected-pending-sha256", self.digest, "--apply"]
        out, err = io.StringIO(), io.StringIO()
        with patch("sys.argv", argv), patch.object(reg, "owner_client", side_effect=AssertionError("credential access")), redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(recovery.main(), 1)
        self.assertIn("writer_exclusion_unqualified", err.getvalue())
        self.assertNotIn(self.digest, err.getvalue())
        self.assertFalse(self.archive.exists())

if __name__ == "__main__":
    unittest.main()
