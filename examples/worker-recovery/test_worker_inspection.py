# SPDX-License-Identifier: Apache-2.0
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict

from worker_ledger import Ledger, Unavailable
from worker_inspection import inspect_recovery, RecoverySummary, MAX_BYTES


class RecoveryInspectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = Ledger(self.root)

    def inspect_unchanged(self):
        before = self.ledger.path.read_bytes()
        names = sorted(p.name for p in self.root.iterdir())
        result = inspect_recovery(self.root)
        self.assertEqual(before, self.ledger.path.read_bytes())
        self.assertEqual(names, sorted(p.name for p in self.root.iterdir()))
        return result

    def test_empty_and_settled_history(self):
        self.assertEqual(self.inspect_unchanged(), RecoverySummary("no-recorded-lease", 0, 0))
        lease = self.ledger.admit()
        self.ledger.settle(lease, observed_close=True, succeeded=False)
        self.assertEqual(self.inspect_unchanged(), RecoverySummary("no-recorded-lease", 1, 1))

    def test_unresolved_is_redacted_and_still_denies(self):
        lease = self.ledger.admit()
        result = self.inspect_unchanged()
        self.assertEqual(result, RecoverySummary("unresolved-lease", 1, 0))
        self.assertNotIn(lease, repr(asdict(result)))
        self.assertNotIn(self.ledger.boot, repr(asdict(result)))
        with self.assertRaises(Unavailable):
            Ledger(self.root, create=False).admit()

    def test_abrupt_controller_exit(self):
        result = subprocess.run(
            [sys.executable, "-B", "-c",
             "from worker_ledger import Ledger; import os,sys; Ledger(sys.argv[1],create=False).admit(); os._exit(17)",
             str(self.root)], cwd=Path(__file__).parent, timeout=5)
        self.assertEqual(result.returncode, 17)
        self.assertEqual(self.inspect_unchanged(), RecoverySummary("unresolved-lease", 1, 0))
        with self.assertRaises(Unavailable):
            Ledger(self.root, create=False).admit()

    def test_other_boot_and_quarantine(self):
        for epoch, expected in [("other-boot", "different-boot"), ("quarantine-restore", "quarantined")]:
            with self.subTest(epoch=epoch):
                with sqlite3.connect(self.ledger.path) as db:
                    db.execute("UPDATE state SET boot=?", (epoch,))
                self.assertEqual(self.inspect_unchanged().state, expected)
                with self.assertRaises(Unavailable):
                    Ledger(self.root, create=False).admit()

    def test_missing_and_symlink_never_create(self):
        self.ledger.path.unlink()
        with self.assertRaises(Unavailable):
            inspect_recovery(self.root)
        self.assertFalse(self.ledger.path.exists())
        target = self.root / "other"
        target.write_text("unchanged")
        self.ledger.path.symlink_to(target)
        with self.assertRaises(Unavailable):
            inspect_recovery(self.root)
        self.assertEqual(target.read_text(), "unchanged")

    def test_nonprivate_and_oversized_refused(self):
        self.root.chmod(0o755)
        with self.assertRaises(Unavailable):
            inspect_recovery(self.root)
        self.root.chmod(0o700)
        self.ledger.path.chmod(0o644)
        with self.assertRaises(Unavailable):
            inspect_recovery(self.root)
        self.ledger.path.chmod(0o600)
        with self.ledger.path.open("ab") as f:
            f.truncate(MAX_BYTES + 1)
        with self.assertRaises(Unavailable):
            inspect_recovery(self.root)

    def test_invalid_rows_and_unknown_schema_refused(self):
        with sqlite3.connect(self.ledger.path) as db:
            db.execute("UPDATE state SET lease='invalid'")
        with self.assertRaises(Unavailable):
            inspect_recovery(self.root)
        with sqlite3.connect(self.ledger.path) as db:
            db.execute("UPDATE state SET lease=NULL")
            db.execute("CREATE TABLE unexpected (value INTEGER)")
        with self.assertRaises(Unavailable):
            inspect_recovery(self.root)


if __name__ == "__main__":
    unittest.main()
