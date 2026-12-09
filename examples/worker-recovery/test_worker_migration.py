import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from worker_ledger import Ledger, Unavailable, MAX_COOLDOWN_NS
from worker_migration import migrate, LEGACY

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name)
        self.path=self.dir/"worker.sqlite3"
        self.boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(fd)
        self.now=time.monotonic_ns()
        with sqlite3.connect(self.path) as db:
            for sql in LEGACY.values(): db.execute(sql)
            db.execute("INSERT INTO state VALUES(1,?,NULL)",(self.boot,))
            db.execute("INSERT INTO starts VALUES(?)",(self.now,))

    def test_migration_preserves_history_and_conservative_cooldown(self):
        with patch("worker_migration.time.monotonic_ns",return_value=self.now):
            migrate(self.dir,offline_confirmed=True)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT ns FROM starts").fetchall(),[(self.now,)])
        with patch("worker_ledger.time.monotonic_ns",return_value=self.now):
            with self.assertRaises(Unavailable): Ledger(self.dir).admit()
        with patch("worker_ledger.time.monotonic_ns",return_value=self.now+MAX_COOLDOWN_NS):
            l=Ledger(self.dir); l.settle(l.admit(),observed_close=True,succeeded=True)
        with self.assertRaises(Unavailable): migrate(self.dir,offline_confirmed=True)

    def test_unresolved_lease_and_other_boot_never_migrate(self):
        for boot,lease in [(self.boot,"a"*64),("different-boot",None)]:
            with sqlite3.connect(self.path) as db: db.execute("UPDATE state SET boot=?,lease=?",(boot,lease))
            with self.assertRaises(Unavailable): migrate(self.dir,offline_confirmed=True)
            with sqlite3.connect(self.path) as db:
                self.assertEqual(db.execute("SELECT boot,lease FROM state").fetchone(),(boot,lease))
                self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='circuit'").fetchone())

    def test_requires_explicit_offline_confirmation(self):
        with self.assertRaises(Unavailable): migrate(self.dir)

    def test_unknown_schema_refused(self):
        with sqlite3.connect(self.path) as db: db.execute("CREATE TABLE unexpected(x)")
        with self.assertRaises(Unavailable): migrate(self.dir,offline_confirmed=True)

if __name__=="__main__": unittest.main()
