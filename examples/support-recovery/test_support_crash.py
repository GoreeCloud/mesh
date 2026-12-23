"""Abrupt child-only process exit against disposable synthetic ledgers."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from support_ledger import SupportLedger, Unavailable
from support_adapter import SupportAdapter
from support_recipient import Recipient

# Public, deterministic test-only keys. Never use for real data.
BINDING = b"A" * 32
PROOF = b"B" * 32
PAYLOAD = b"synthetic crash recovery test"
REQUEST = "crash-fixture"
EXIT = 73

class InterruptedLedger(SupportLedger):
    armed = False

    @contextmanager
    def transaction(self):
        with super().transaction() as db:
            yield db
            if self.armed:
                # Actual SQLite write remains uncommitted. No Python cleanup.
                os._exit(EXIT)

def recipient(root, ledger=None):
    return Recipient(ledger if ledger is not None else SupportLedger(root / "recipient"),
                     binding_key=BINDING, receipt_key=PROOF, authorize=lambda *_: True)

def adapter(root, ledger=None, deliver=None):
    r = recipient(root)
    return SupportAdapter(ledger if ledger is not None else SupportLedger(root / "host"),
                          binding_key=BINDING, receipt_key=PROOF, authorize=lambda *_: True,
                          deliver=r.deliver if deliver is None else deliver, lookup=r.lookup)

def child(root, mode):
    # Only invoked by tests with a newly created TemporaryDirectory.
    if mode == "reservation-precommit":
        ledger = InterruptedLedger(root / "host")
        a = adapter(root, ledger)
        ledger.armed = True
        a.submit(REQUEST, PAYLOAD)
    elif mode == "reservation-committed":
        adapter(root, deliver=lambda *_: os._exit(EXIT)).submit(REQUEST, PAYLOAD)
    elif mode == "recipient-precommit":
        ledger = InterruptedLedger(root / "recipient")
        r = recipient(root, ledger)
        ledger.armed = True
        adapter(root, deliver=r.deliver).submit(REQUEST, PAYLOAD)
    elif mode == "recipient-committed":
        def lost(op, payload):
            recipient(root).deliver(op, payload)
            os._exit(EXIT)
        adapter(root, deliver=lost).submit(REQUEST, PAYLOAD)
    elif mode == "settlement-precommit":
        ledger = InterruptedLedger(root / "host")
        def handoff(op, payload):
            receipt = recipient(root).deliver(op, payload)
            ledger.armed = True
            return receipt
        adapter(root, ledger, handoff).submit(REQUEST, PAYLOAD)
    elif mode == "settlement-committed":
        adapter(root).submit(REQUEST, PAYLOAD)
        os._exit(EXIT)
    elif mode == "recipient-replay":
        op = adapter(root).operation(REQUEST, PAYLOAD)
        print(json.dumps(recipient(root).deliver(op, PAYLOAD)))
        return
    else:
        raise RuntimeError("unknown test scenario")
    raise RuntimeError("expected abrupt exit did not occur")

class CrashRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ("host", "recipient"):
            (self.root / name).mkdir(mode=0o700)
        SupportLedger(self.root / "host", initialize=True)
        Recipient.initialize(self.root / "recipient")

    def run_child(self, mode):
        return subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--child", str(self.root), mode],
                              capture_output=True, text=True, timeout=15, check=False)

    def crash(self, mode):
        result = self.run_child(mode)
        self.assertEqual(result.returncode, EXIT, result.stderr)
        self.assertEqual(result.stdout, "")

    def rows(self, name):
        with SupportLedger(self.root / name).transaction() as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            return db.execute("SELECT state,reference FROM requests").fetchall()

    def assert_pending_without_recipient(self):
        self.assertEqual(self.rows("host"), [("pending", None)])
        self.assertEqual(self.rows("recipient"), [])
        with self.assertRaises(Unavailable):
            adapter(self.root).submit(REQUEST, PAYLOAD)
        with self.assertRaises(Unavailable):
            adapter(self.root).reconcile(REQUEST, PAYLOAD)
        self.assertEqual(self.rows("recipient"), [])

    def assert_reconcile_once(self):
        self.assertEqual(self.rows("host"), [("pending", None)])
        owner = self.rows("recipient")
        self.assertEqual(len(owner), 1)
        self.assertEqual(owner[0][0], "accepted")
        with self.assertRaises(Unavailable):
            adapter(self.root).submit(REQUEST, PAYLOAD)
        result = adapter(self.root).reconcile(REQUEST, PAYLOAD)
        self.assertEqual(result["reference"], owner[0][1])
        self.assertEqual(self.rows("host"), owner)
        self.assertEqual(adapter(self.root).submit(REQUEST, PAYLOAD), result)
        self.assertEqual(self.rows("recipient"), owner)

    def test_exit_before_reservation_commit(self):
        self.crash("reservation-precommit")
        self.assertEqual(self.rows("host"), [])
        self.assertEqual(self.rows("recipient"), [])
        self.assertEqual(adapter(self.root).submit(REQUEST, PAYLOAD)["state"], "accepted")
        self.assertEqual(len(self.rows("recipient")), 1)

    def test_exit_after_reservation_before_handoff(self):
        self.crash("reservation-committed")
        self.assert_pending_without_recipient()

    def test_exit_before_recipient_commit(self):
        self.crash("recipient-precommit")
        self.assert_pending_without_recipient()

    def test_exit_after_recipient_commit_before_receipt(self):
        self.crash("recipient-committed")
        self.assert_reconcile_once()

    def test_exit_before_coordinator_settlement_commit(self):
        self.crash("settlement-precommit")
        self.assert_reconcile_once()

    def test_exit_after_coordinator_settlement_before_response(self):
        self.crash("settlement-committed")
        owner = self.rows("recipient")
        self.assertEqual(len(owner), 1)
        self.assertEqual(self.rows("host"), owner)
        self.assertEqual(adapter(self.root).submit(REQUEST, PAYLOAD)["reference"], owner[0][1])
        self.assertEqual(self.rows("recipient"), owner)

    def test_independent_process_replays_one_acceptance(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.run_child("recipient-replay"), range(8)))
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr)
        receipts = [json.loads(result.stdout) for result in results]
        self.assertTrue(all(r == receipts[0] for r in receipts))
        self.assertEqual(self.rows("recipient"), [("accepted", receipts[0]["reference"])])

if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
