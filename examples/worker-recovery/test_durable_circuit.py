import tempfile
import unittest
from unittest.mock import patch
from worker_ledger import Ledger, Unavailable

class CircuitTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=self.tmp.name
        self.clock=patch("worker_ledger.time.monotonic_ns",return_value=10_000_000_000)
        self.now=self.clock.start()
        self.addCleanup(self.clock.stop)

    def fail(self):
        l=Ledger(self.path)
        l.settle(l.admit(),observed_close=True,succeeded=False)

    def test_open_survives_restart_and_probe_backoff(self):
        for _ in range(3): self.fail()
        with self.assertRaises(Unavailable): Ledger(self.path).admit()
        self.now.return_value+=1_000_000_000
        self.fail()
        self.now.return_value+=1_000_000_000
        with self.assertRaises(Unavailable): Ledger(self.path).admit()
        self.now.return_value+=1_000_000_000
        l=Ledger(self.path); lease=l.admit()
        with self.assertRaises(Unavailable): Ledger(self.path).admit()
        l.settle(lease,observed_close=True,succeeded=True)
        Ledger(self.path).admit()

    def test_missing_outcome_never_clears_lease(self):
        l=Ledger(self.path); lease=l.admit()
        with self.assertRaises(Unavailable): l.settle(lease,observed_close=True)
        with self.assertRaises(Unavailable): Ledger(self.path).admit()

    def test_success_resets_consecutive_failures(self):
        self.fail();self.fail()
        l=Ledger(self.path);l.settle(l.admit(),observed_close=True,succeeded=True)
        self.fail();self.fail()
        Ledger(self.path).admit()

if __name__=="__main__": unittest.main()
