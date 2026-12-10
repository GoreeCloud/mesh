import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from support_ledger import SupportLedger, Unavailable

class SupportLedgerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.ledger = SupportLedger(self.directory,initialize=True)
        self.args = ("synthetic-scope","request-1","private-route","a"*64)

    def test_restart_blocks_duplicate(self):
        self.assertTrue(self.ledger.reserve(*self.args)["admitted"])
        reopened = SupportLedger(self.directory)
        self.assertEqual(reopened.reserve(*self.args),{"admitted":False,"state":"pending","reference":None})

    def test_concurrent_reservations_one_winner(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: SupportLedger(self.directory).reserve(*self.args),range(16)))
        self.assertEqual(sum(r["admitted"] for r in results),1)

    def test_route_and_content_conflict(self):
        self.ledger.reserve(*self.args)
        for route,binding in [("other-route","a"*64),("private-route","b"*64)]:
            with self.assertRaises(Unavailable):
                self.ledger.reserve(*self.args[:2],route,binding)

    def test_verified_reconciliation_survives_reopen(self):
        self.ledger.reserve(*self.args)
        expected = (*self.args,"receipt-1")
        result = self.ledger.reconcile(*expected,verify=lambda value:value==expected)
        self.assertEqual(result["state"],"accepted")
        reopened = SupportLedger(self.directory)
        self.assertEqual(reopened.reserve(*self.args),result)
        self.assertEqual(reopened.reconcile(*expected,verify=lambda _:True),result)
        with self.assertRaises(Unavailable):
            reopened.reconcile(*self.args,"receipt-2",verify=lambda _:True)

    def test_unverified_receipt_preserves_pending(self):
        self.ledger.reserve(*self.args)
        for verifier in [lambda _:False,lambda _:1,lambda _:1/0]:
            with self.assertRaises(Unavailable):
                self.ledger.reconcile(*self.args,"receipt-1",verify=verifier)
        self.assertEqual(self.ledger.reserve(*self.args)["state"],"pending")

    def test_unknown_operation_and_scope_mismatch(self):
        with self.assertRaises(Unavailable):
            self.ledger.reconcile(*self.args,"receipt-1",verify=lambda _:True)
        self.ledger.reserve(*self.args)
        with self.assertRaises(Unavailable):
            self.ledger.reconcile("other-scope",*self.args[1:],"receipt-1",verify=lambda _:True)

    def test_missing_or_insecure_ledger_fails_closed(self):
        self.ledger.reserve(*self.args)
        p = self.directory/"support.sqlite3"
        p.chmod(0o644)
        with self.assertRaises(Unavailable):
            SupportLedger(self.directory)
        p.chmod(0o600)
        p.unlink()
        with self.assertRaises(Unavailable):
            SupportLedger(self.directory)
        self.assertFalse(p.exists())

    def test_exclusive_initialization_and_invalid_fields(self):
        with self.assertRaises(Unavailable):
            SupportLedger(self.directory,initialize=True)
        with self.assertRaises(Unavailable):
            self.ledger.reserve("bad scope",*self.args[1:])
        with self.assertRaises(Unavailable):
            self.ledger.reserve(*self.args[:3],"not-a-binding")
        self.assertTrue(self.ledger.reserve(*self.args)["admitted"])

if __name__ == "__main__":
    unittest.main()
