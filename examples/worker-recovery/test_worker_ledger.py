import multiprocessing as mp
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from worker_ledger import Ledger, Unavailable, LIMIT

def attempt(path, gate, result):
    ledger = Ledger(path)
    gate.wait()
    try:
        ledger.admit()
        result.put("admitted")
    except Unavailable:
        result.put("denied")

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = self.tmp.name

    def test_restart_retains_unresolved_lease_and_requires_exact_close(self):
        first = Ledger(self.path)
        lease = first.admit()
        second = Ledger(self.path)
        with self.assertRaises(Unavailable): second.admit()
        with self.assertRaises(Unavailable): second.settle(lease, observed_close=False,succeeded=True)
        with self.assertRaises(Unavailable): second.settle("0"*64, observed_close=True,succeeded=True)
        second.settle(lease, observed_close=True,succeeded=True)
        new = second.admit()
        self.assertNotEqual(new, lease)
        with self.assertRaises(Unavailable): second.settle(lease, observed_close=True,succeeded=True)

    def test_transactions_sync_journal_removal(self):
        # 3 is EXTRA. FULL (2) can lose a committed admission on power loss;
        # scripts/qualify-ledger-reboot.sh shows the effect in a real guest.
        with Ledger(self.path).transaction() as db:
            self.assertEqual(db.execute("PRAGMA synchronous").fetchone(), (3,))

    def test_abrupt_coordinator_exit_does_not_release_lease(self):
        Ledger(self.path)
        result=subprocess.run([sys.executable, "-B", "-c",
            "from worker_ledger import Ledger; import os,sys; Ledger(sys.argv[1]).admit(); os._exit(17)",
            self.path], cwd=Path(__file__).parent, timeout=5, check=False)
        self.assertEqual(result.returncode,17)
        with self.assertRaises(Unavailable): Ledger(self.path).admit()

    def test_missing_database_is_not_recreated_by_active_or_restarted_worker(self):
        ledger = Ledger(self.path)
        lease = ledger.admit()
        ledger.path.unlink()
        with self.assertRaises(Unavailable):
            ledger.settle(lease, observed_close=True, succeeded=True)
        with self.assertRaises(Unavailable):
            Ledger(self.path, create=False)
        self.assertFalse(ledger.path.exists())

    def test_missing_existing_state_is_not_reinitialized(self):
        ledger=Ledger(self.path)
        with sqlite3.connect(ledger.path) as db: db.execute("DELETE FROM state")
        with self.assertRaises(Unavailable): Ledger(self.path)

    def test_budget_survives_restart(self):
        for _ in range(LIMIT):
            ledger = Ledger(self.path)
            ledger.settle(ledger.admit(), observed_close=True,succeeded=True)
        with self.assertRaises(Unavailable): Ledger(self.path).admit()

    def test_two_processes_cannot_admit_same_slot(self):
        Ledger(self.path)
        ctx = mp.get_context("spawn")
        gate, result = ctx.Event(), ctx.Queue()
        ps = [ctx.Process(target=attempt,args=(self.path,gate,result)) for _ in range(2)]
        try:
            for p in ps: p.start()
            gate.set()
            self.assertEqual(sorted(result.get(timeout=5) for _ in ps), ["admitted","denied"])
            for p in ps:
                p.join(5)
                self.assertEqual(p.exitcode,0)
        finally:
            for p in ps:
                if p.is_alive(): p.terminate()
                p.join()

    def test_changed_boot_is_fail_closed(self):
        ledger=Ledger(self.path)
        with sqlite3.connect(ledger.path) as db: db.execute("UPDATE state SET boot='other-boot'")
        with self.assertRaises(Unavailable): Ledger(self.path).admit()

    def test_reject_nonprivate_directory_and_symlink(self):
        os.chmod(self.path,0o755)
        with self.assertRaises(Unavailable): Ledger(self.path)
        os.chmod(self.path,0o700)
        target=Path(self.path)/"other"
        target.write_text("untouched")
        (Path(self.path)/"worker.sqlite3").symlink_to(target)
        with self.assertRaises(Unavailable): Ledger(self.path)
        self.assertEqual(target.read_text(),"untouched")

if __name__=="__main__": unittest.main()
