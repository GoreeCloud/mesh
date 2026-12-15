import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from worker_ledger import Ledger, Unavailable
from worker_backup import snapshot, restore_quarantined

class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=[tempfile.TemporaryDirectory() for _ in range(3)]
        for d in self.tmp: self.addCleanup(d.cleanup)
        self.src,self.backup,self.recovery=[Path(d.name) for d in self.tmp]

    def test_snapshot_and_restore_preserve_unresolved_lease_but_deny_admission(self):
        l=Ledger(self.src);lease=l.admit()
        snapshot(self.src,self.backup)
        restore_quarantined(self.backup,self.recovery)
        restored=Ledger(self.recovery)
        with sqlite3.connect(restored.path) as db:
            self.assertEqual(db.execute("SELECT boot,lease FROM state").fetchone(),("quarantine-restore",lease))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM starts").fetchone()[0],1)
        with self.assertRaises(Unavailable): restored.admit()
        with self.assertRaises(Unavailable): restored.settle(lease,observed_close=True,succeeded=True)
        l.settle(lease,observed_close=True,succeeded=True)
        l.admit()

    def test_stale_idle_backup_cannot_admit_or_overwrite(self):
        l=Ledger(self.src)
        snapshot(self.src,self.backup)
        l.admit()
        restore_quarantined(self.backup,self.recovery)
        with self.assertRaises(Unavailable): Ledger(self.recovery).admit()
        with self.assertRaises(Unavailable): snapshot(self.src,self.backup)
        with self.assertRaises(Unavailable): restore_quarantined(self.backup,self.src)

    def test_failed_publication_leaves_no_active_path_or_stage(self):
        Ledger(self.src)
        with patch("worker_backup.os.link",side_effect=OSError):
            with self.assertRaises(Unavailable): snapshot(self.src,self.backup)
        self.assertEqual(list(self.backup.iterdir()),[])

    def test_publication_observes_quarantine_before_link(self):
        import os
        Ledger(self.src)
        real_link=os.link
        def inspect_stage(src,dst,**kwargs):
            with sqlite3.connect(src) as db:
                self.assertEqual(db.execute("SELECT boot FROM state").fetchone(),("quarantine-restore",))
            return real_link(src,dst,**kwargs)
        with patch("worker_backup.os.link",side_effect=inspect_stage):
            snapshot(self.src,self.backup)
            restore_quarantined(self.backup,self.recovery)
        with self.assertRaises(Unavailable): Ledger(self.recovery).admit()

    def test_migrated_ledger_history_and_cooldown_survive_quarantine_restore(self):
        import time
        from worker_migration import LEGACY, migrate
        from worker_ledger import MAX_COOLDOWN_NS
        source = self.src / "worker.sqlite3"
        source.touch(mode=0o600, exist_ok=False)
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        now = time.monotonic_ns()
        with sqlite3.connect(source) as db:
            for sql in LEGACY.values():
                db.execute(sql)
            db.execute("INSERT INTO state VALUES(1,?,NULL)", (boot,))
            db.execute("INSERT INTO starts VALUES(?)", (now,))
        with patch("worker_migration.time.monotonic_ns", return_value=now):
            migrate(self.src, offline_confirmed=True)
        snapshot(self.src, self.backup)
        restore_quarantined(self.backup, self.recovery)
        restored = Ledger(self.recovery)
        with sqlite3.connect(restored.path) as db:
            self.assertEqual(db.execute("SELECT boot,lease FROM state").fetchone(),
                             ("quarantine-restore", None))
            self.assertEqual(db.execute("SELECT ns FROM starts").fetchall(), [(now,)])
            self.assertEqual(db.execute("SELECT failures,until_ns,backoff FROM circuit").fetchone(),
                             (3, now + MAX_COOLDOWN_NS, MAX_COOLDOWN_NS))
        with patch("worker_ledger.time.monotonic_ns", return_value=now):
            with self.assertRaises(Unavailable):
                Ledger(self.src).admit()
        with patch("worker_ledger.time.monotonic_ns", return_value=now + MAX_COOLDOWN_NS):
            with self.assertRaises(Unavailable):
                restored.admit()
            original = Ledger(self.src)
            original.settle(original.admit(), observed_close=True, succeeded=True)

    def test_invalid_database_fails_and_removes_incomplete_output(self):
        source=self.src/"worker.sqlite3"
        source.write_bytes(b"not a database")
        source.chmod(0o600)
        with self.assertRaises(Unavailable): snapshot(self.src,self.backup)
        self.assertFalse((self.backup/"worker.snapshot.sqlite3").exists())

if __name__=="__main__": unittest.main()
