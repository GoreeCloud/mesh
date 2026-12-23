import tempfile
import unittest
from unittest.mock import patch
from test_worker_slots import instance
from worker_ledger import Ledger, Unavailable
from worker_coordinator import run

class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=str(instance(self.tmp.name))

    def test_success_and_timeout_reclaim_exact_lease(self):
        self.assertEqual(run(self.path,"ok"),"ok")
        self.assertEqual(run(self.path,"hang"),"unavailable")
        self.assertEqual(run(self.path,"ok"),"ok")

    def test_confirmed_failures_open_persistent_circuit(self):
        for _ in range(3):
            self.assertEqual(run(self.path,"hang"),"unavailable")
        with self.assertRaises(Unavailable): run(self.path,"ok")

    def test_launch_failure_retains_lease_across_restart(self):
        with patch("worker_coordinator.subprocess.Popen",side_effect=OSError):
            with self.assertRaises(Unavailable): run(self.path,"ok")
        with self.assertRaises(Unavailable): Ledger(self.path).admit()

    def test_unrecognized_supervisor_exit_retains_lease(self):
        from pathlib import Path
        # Test-only substitution; public run accepts no executable path.
        f=Path(self.path)/"fixture.py"
        f.write_text("print('unexpected')")
        with patch("worker_coordinator.WATCHDOG",f):
            with self.assertRaises(Unavailable): run(self.path,"ok")
        with self.assertRaises(Unavailable): Ledger(self.path).admit()

    def test_invalid_mode_never_reserves_lease(self):
        with self.assertRaises(Unavailable): run(self.path,"other")
        self.assertEqual(run(self.path,"ok"),"ok")

if __name__=="__main__": unittest.main()
