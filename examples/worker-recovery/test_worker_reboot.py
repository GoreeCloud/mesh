# SPDX-License-Identifier: Apache-2.0
"""Ledger recovery across a simulated boot change; no machine is restarted."""
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import worker_presence
from test_worker_slots import instance
from worker_backup import restore_quarantined, snapshot
from worker_coordinator import run
from worker_inspection import RecoverySummary, inspect_recovery
from worker_ledger import LIMIT, Ledger, Unavailable, boot_id
from worker_presence import NAME, announced, hold, is_host_boot
from worker_reconcile import advance_boot, reconcile

HERE = Path(__file__).resolve().parent
EARLIER = "11111111-2222-4333-8444-555555555555"


def earlier_boot():
    return patch("worker_ledger.boot_id", return_value=EARLIER)


class RebootTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = instance(tmp.name)
        self.db = self.root / "worker.sqlite3"

    def orphan(self):
        with patch("worker_coordinator.subprocess.Popen", side_effect=OSError):
            with self.assertRaises(Unavailable):
                run(self.root, "ok")

    def refused(self, root=None):
        root = root or self.root
        paths = [root / "worker.sqlite3", root / NAME]
        before = [p.read_bytes() if p.exists() else None for p in paths]
        with self.assertRaises(Unavailable):
            advance_boot(root)
        self.assertEqual(before, [p.read_bytes() if p.exists() else None for p in paths])

    def rows(self, sql):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql).fetchall()

    def test_clean_instance_works_again(self):
        with earlier_boot():
            self.assertEqual(run(self.root, "ok"), "ok")
        with self.assertRaises(Unavailable):
            run(self.root, "ok")
        with self.assertRaises(Unavailable):
            reconcile(self.root)
        self.assertIs(advance_boot(self.root), True)
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 1, 0))
        self.assertIs(advance_boot(self.root), False)
        self.assertEqual(run(self.root, "ok"), "ok")

    def test_outstanding_lease_becomes_a_failure(self):
        with earlier_boot():
            self.orphan()
        self.assertTrue(advance_boot(self.root))
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 1, 1))
        self.assertIs(reconcile(self.root), False)
        self.assertEqual(run(self.root, "ok"), "ok")

    def test_launch_budget_is_not_reset(self):
        with earlier_boot():
            self.assertEqual(run(self.root, "ok"), "ok")
        # Times from a longer earlier uptime would look like the future.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executemany("INSERT INTO starts VALUES(?)", [(2**62 + i,) for i in range(LIMIT - 1)])
        before = time.monotonic_ns()
        self.assertTrue(advance_boot(self.root))
        starts = [ns for (ns,) in self.rows("SELECT ns FROM starts")]
        self.assertEqual(len(starts), LIMIT)
        self.assertTrue(all(before <= ns <= time.monotonic_ns() for ns in starts))
        with self.assertRaisesRegex(Unavailable, "launch budget exhausted"):
            run(self.root, "ok")

    def test_open_circuit_restarts_its_cooldown(self):
        with earlier_boot():
            for _ in range(3):
                self.orphan()
                self.assertTrue(reconcile(self.root))
        backoff = self.rows("SELECT backoff FROM circuit")[0][0]
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE circuit SET until_ns=1")  # Already past on this boot.
        before = time.monotonic_ns()
        self.assertTrue(advance_boot(self.root))
        failures, until, after = self.rows("SELECT failures,until_ns,backoff FROM circuit")[0]
        self.assertEqual((failures, after), (3, backoff))
        self.assertGreaterEqual(until, before + backoff)
        with self.assertRaisesRegex(Unavailable, "circuit open"):
            run(self.root, "ok")

    def test_other_machine_is_refused(self):
        with earlier_boot(), patch("worker_presence.host_binding", return_value="a" * 64):
            self.orphan()
        self.refused()

    def test_binding_covers_the_recorded_boot(self):
        with earlier_boot():
            self.orphan()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE state SET boot='99999999-2222-4333-8444-555555555555'")
        self.refused()

    def test_no_usable_machine_id(self):
        real = Path.read_text
        for value in ("", "uninitialized\n", None):
            def read(path, *args, **kwargs):
                if str(path) == "/etc/machine-id":
                    if value is None:
                        raise FileNotFoundError
                    return value
                return real(path, *args, **kwargs)
            with self.subTest(value=value), tempfile.TemporaryDirectory() as d:
                root = instance(d)
                with patch.object(Path, "read_text", read):
                    with earlier_boot():
                        self.assertEqual(run(root, "ok"), "ok")
                    self.refused(root)
                self.refused(root)

    def test_missing_or_older_presence_file(self):
        with earlier_boot():
            self.orphan()
        presence = self.root / NAME
        record = presence.read_bytes()
        self.assertEqual(len(record), 128)
        for content in (b"", record[:64], record[:-1], record + b"x", b"\xff" * 128):
            presence.write_bytes(content)
            self.refused()
        presence.unlink()
        self.refused()
        self.assertFalse(presence.exists())

    def test_quarantined_copy_is_refused(self):
        with earlier_boot():
            self.orphan()
        backup, restored = self.root / "backup", self.root / "restored"
        backup.mkdir(mode=0o700)
        restored.mkdir(mode=0o700)
        snapshot(self.root, backup)
        restore_quarantined(backup, restored)
        for boot in ("quarantine-restore", EARLIER):
            with hold(restored, create=True) as fd:
                worker_presence.announce(fd, "0" * 64, boot)
            self.refused(restored)
        self.assertEqual(inspect_recovery(restored).state, "quarantined")

    def test_held_lock_refuses(self):
        with earlier_boot():
            self.orphan()
        with hold(self.root, create=False):
            self.refused()
        self.assertTrue(advance_boot(self.root))

    def test_current_boot_keeps_an_outstanding_lease_name(self):
        self.orphan()
        record = (self.root / NAME).read_bytes()
        self.assertIs(advance_boot(self.root), False)
        self.assertEqual((self.root / NAME).read_bytes(), record)
        self.assertEqual(inspect_recovery(self.root).state, "unresolved-lease")
        self.assertTrue(reconcile(self.root))

    def test_interrupted_binding_is_repaired_by_a_rerun(self):
        with earlier_boot():
            self.assertEqual(run(self.root, "ok"), "ok")
        with patch("worker_reconcile.announce", side_effect=OSError):
            with self.assertRaises(OSError):
                advance_boot(self.root)
        self.assertIs(advance_boot(self.root), False)
        with hold(self.root, create=False) as fd:
            self.assertTrue(is_host_boot(announced(fd)[1], boot_id()))

    def test_unused_instance_survives_two_reboots(self):
        target = self.root / "alpha"
        initialize = [sys.executable, "-I", "-B", str(HERE / "worker_coordinator.py"), "--initialize", str(target)]
        subprocess.run(initialize, check=True, timeout=5)
        for boot in (EARLIER, "66666666-2222-4333-8444-555555555555"):
            with patch("worker_ledger.boot_id", return_value=boot):
                self.assertTrue(advance_boot(target))
        self.assertTrue(advance_boot(target))
        self.assertEqual(run(target, "ok"), "ok")

    def test_machine_id_is_not_stored(self):
        with earlier_boot():
            self.orphan()
        record = (self.root / NAME).read_text()
        self.assertNotIn(Path("/etc/machine-id").read_text().strip(), record)
        self.assertNotIn(EARLIER, record)

    def test_command_output_is_fixed(self):
        def command(*args):
            r = subprocess.run([sys.executable, "-I", "-B", str(HERE / "worker_reconcile.py"), *args],
                               capture_output=True, timeout=5, env={"LANG": "C.UTF-8"})
            return r.returncode, r.stdout, r.stderr
        root = str(self.root)
        with earlier_boot():
            self.orphan()
        for args in (("--after-reboot",), (root, "--after-reboot"), ("--after-reboot", root, root), (root,)):
            self.assertEqual(command(*args), (1, b"", b""))
        self.assertEqual(command("--after-reboot", root), (0, b"MESH_BOOT_ADVANCED\n", b""))
        self.assertEqual(command("--after-reboot", root), (0, b"MESH_BOOT_CURRENT\n", b""))


if __name__ == "__main__":
    unittest.main()
