# SPDX-License-Identifier: Apache-2.0
"""Real process deaths against the orphan reconciliation boundary."""
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from test_worker_slots import instance
from worker_backup import restore_quarantined, snapshot
from worker_coordinator import run
from worker_inspection import RecoverySummary, inspect_recovery
from worker_ledger import Ledger, Unavailable
from worker_presence import NAME, hold
from worker_reconcile import reconcile

HERE = Path(__file__).resolve().parent


def children(pid):
    try:
        return [int(p) for p in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]
    except (FileNotFoundError, ProcessLookupError):
        return []


def eventually(check, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition not reached")


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = instance(tmp.name)
        self.ledger = Ledger(self.root)

    def refused(self):
        """Refusal must leave the ledger and presence bytes untouched."""
        paths = [self.ledger.path, self.root / NAME]
        before = [p.read_bytes() if p.exists() else None for p in paths]
        with self.assertRaises(Unavailable):
            reconcile(self.root)
        self.assertEqual(before, [p.read_bytes() if p.exists() else None for p in paths])

    def launch(self, code=HERE):
        """Start a real hanging launch and return (coordinator, watchdog, worker)."""
        proc = subprocess.Popen(
            [sys.executable, "-I", "-B", str(code / "worker_coordinator.py"), str(self.root), "hang"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop, proc)
        watchdog = eventually(lambda: children(proc.pid))[0]
        self.addCleanup(self.kill, watchdog)
        worker = eventually(lambda: children(watchdog))[0]
        self.addCleanup(self.kill, worker)
        return proc, watchdog, worker

    @staticmethod
    def kill(pid):
        # Only signal a process still running this fixture's isolated Python.
        try:
            if b"-I" in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0"):
                os.kill(pid, signal.SIGKILL)
        except (FileNotFoundError, ProcessLookupError):
            pass

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdin.close()

    def settled(self):
        def attempt():
            try:
                return reconcile(self.root)
            except Unavailable:
                return False
        return eventually(attempt)

    def test_nothing_outstanding(self):
        self.refused()  # No launch has ever created a presence file.
        self.assertEqual(run(self.root, "ok"), "ok")
        self.assertIs(reconcile(self.root), False)
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 1, 0))

    def test_coordinator_death(self):
        proc, _, _ = self.launch()
        self.refused()
        proc.kill()
        proc.wait()
        with self.assertRaises(Unavailable):
            Ledger(self.root, create=False).admit()
        self.assertTrue(self.settled())
        # The launch stays charged and is recorded as one failure.
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 1, 1))
        self.assertIs(reconcile(self.root), False)
        self.assertEqual(run(self.root, "ok"), "ok")

    def test_confined_worker_dies_with_its_watchdog(self):
        proc, watchdog, worker = self.launch()
        # Wait for the filter; the parent-death signal is set before it.
        eventually(lambda: "Seccomp:\t2" in Path(f"/proc/{worker}/status").read_text())
        os.kill(watchdog, signal.SIGSTOP)
        proc.kill()
        proc.wait()
        self.refused()
        os.kill(watchdog, signal.SIGKILL)
        self.assertTrue(self.settled())

    def test_surviving_worker_blocks_after_supervisors_die(self):
        # Substitute an unconfined worker, which can outlive its watchdog.
        staged = tempfile.TemporaryDirectory()
        self.addCleanup(staged.cleanup)
        code = Path(staged.name)
        for name in ("worker_coordinator.py", "worker_ledger.py", "worker_presence.py", "worker_watchdog.py"):
            shutil.copy(HERE / name, code)
        (code / "worker_sandbox.py").write_text("import time; time.sleep(60)")
        proc, watchdog, worker = self.launch(code)
        # Freeze the watchdog, so it cannot reap the worker when its pipe closes.
        os.kill(watchdog, signal.SIGSTOP)
        proc.kill()
        proc.wait()
        self.refused()
        os.kill(watchdog, signal.SIGKILL)
        # The worker is handed to another parent once the watchdog has died.
        eventually(lambda: not children(watchdog))
        self.assertTrue(Path(f"/proc/{worker}/cmdline").read_bytes(), "worker did not survive")
        for _ in range(5):
            self.refused()
            with self.assertRaises(Unavailable):
                run(self.root, "ok")
        os.kill(worker, signal.SIGKILL)
        self.assertTrue(self.settled())
        self.assertEqual(run(self.root, "ok"), "ok")

    def test_paused_coordinator_blocks_after_its_worker_ended(self):
        proc, watchdog, _ = self.launch()
        os.kill(proc.pid, signal.SIGSTOP)
        try:
            # The watchdog's own deadline reaps the worker, then it exits.
            eventually(lambda: Path(f"/proc/{watchdog}/stat").read_text().rsplit(") ", 1)[1][0] == "Z")
            self.refused()
        finally:
            os.kill(proc.pid, signal.SIGCONT)
        proc.wait(timeout=5)
        self.assertIs(reconcile(self.root), False)

    def test_failed_launch_is_recoverable(self):
        with patch("worker_coordinator.subprocess.Popen", side_effect=OSError):
            with self.assertRaises(Unavailable):
                run(self.root, "ok")
        self.assertTrue(reconcile(self.root))
        self.assertEqual(run(self.root, "ok"), "ok")

    def test_unannounced_lease_is_never_settled(self):
        self.ledger.admit()
        self.refused()
        with hold(self.root, create=True):
            pass
        self.refused()

    def test_binding_must_match_the_outstanding_lease(self):
        self.assertEqual(run(self.root, "ok"), "ok")
        self.ledger.admit()  # Later lease, not named by the presence file.
        self.refused()

    def test_replaced_presence_file(self):
        proc, watchdog, _ = self.launch()
        os.kill(watchdog, signal.SIGSTOP)  # Keep the lease outstanding.
        presence = self.root / NAME
        presence.unlink()
        self.refused()
        fd = os.open(presence, os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        self.refused()
        proc.kill()
        proc.wait()
        self.refused()

    def test_unsafe_presence_file(self):
        with patch("worker_coordinator.subprocess.Popen", side_effect=OSError):
            with self.assertRaises(Unavailable):
                run(self.root, "ok")
        presence, other = self.root / NAME, self.root / "other"
        digest = presence.read_bytes()
        presence.chmod(0o644)
        self.refused()
        presence.chmod(0o600)
        os.link(presence, other)
        self.refused()
        other.unlink()
        presence.rename(other)
        presence.symlink_to(other)
        self.refused()
        presence.unlink()
        other.rename(presence)
        for content in (b"", digest + b"x", digest[:-1], b"\xff" * 64):
            presence.write_bytes(content)
            self.refused()
        presence.write_bytes(digest)
        self.assertTrue(reconcile(self.root))

    def test_other_boot_and_quarantined_copy(self):
        with patch("worker_coordinator.subprocess.Popen", side_effect=OSError):
            with self.assertRaises(Unavailable):
                run(self.root, "ok")
        backup, restored = self.root / "backup", self.root / "restored"
        backup.mkdir(mode=0o700)
        restored.mkdir(mode=0o700)
        snapshot(self.root, backup)
        restore_quarantined(backup, restored)
        (restored / NAME).write_bytes((self.root / NAME).read_bytes())
        (restored / NAME).chmod(0o600)
        with self.assertRaises(Unavailable):
            reconcile(restored)
        self.assertEqual(inspect_recovery(restored).state, "quarantined")
        with closing(sqlite3.connect(self.ledger.path)) as db, db:
            db.execute("UPDATE state SET boot='other-boot'")
        self.refused()

    def test_failed_announcement_charges_nothing(self):
        with patch("worker_presence.os.fsync", side_effect=OSError):
            with self.assertRaises(Unavailable):
                run(self.root, "ok")
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 0, 0))
        self.assertEqual(run(self.root, "ok"), "ok")

    def test_new_presence_name_is_synced_once_or_refused(self):
        with patch("worker_presence._sync_directory", side_effect=Unavailable("fixture")):
            with self.assertRaises(Unavailable):
                run(self.root, "ok")
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 0, 0))
        self.assertEqual(run(self.root, "ok"), "ok")
        with patch("worker_presence._sync_directory", side_effect=Unavailable("fixture")):
            self.assertEqual(run(self.root, "ok"), "ok")

    def test_orphans_open_the_circuit(self):
        for _ in range(3):
            with patch("worker_coordinator.subprocess.Popen", side_effect=OSError):
                with self.assertRaises(Unavailable):
                    run(self.root, "ok")
            self.assertTrue(reconcile(self.root))
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 3, 3))
        with self.assertRaisesRegex(Unavailable, "circuit open"):
            run(self.root, "ok")

    def test_command_output_is_fixed(self):
        def command(*args):
            r = subprocess.run([sys.executable, "-I", "-B", str(HERE / "worker_reconcile.py"), *args],
                               capture_output=True, timeout=5, env={"LANG": "C.UTF-8"})
            return r.returncode, r.stdout, r.stderr
        root = str(self.root)
        for args in ((), (root,), (root, "--force"), (str(self.root / "missing"),)):
            self.assertEqual(command(*args), (1, b"", b""))
        with patch("worker_coordinator.subprocess.Popen", side_effect=OSError):
            with self.assertRaises(Unavailable):
                run(self.root, "ok")
        with hold(self.root, create=False):
            self.assertEqual(command(root), (1, b"", b""))
        self.assertEqual(command(root), (0, b"MESH_ORPHAN_SETTLED\n", b""))
        self.assertEqual(command(root), (0, b"MESH_NO_OUTSTANDING_LEASE\n", b""))


if __name__ == "__main__":
    unittest.main()
