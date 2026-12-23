import secrets
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from support_ledger import SupportLedger, Unavailable
from support_adapter import SupportAdapter
from support_recipient import Recipient

class RecipientTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.host=Path(self.temp.name)/"host"
        self.owner=Path(self.temp.name)/"owner"
        self.host.mkdir(mode=0o700)
        self.owner.mkdir(mode=0o700)
        SupportLedger(self.host,initialize=True)
        Recipient.initialize(self.owner)
        self.binding=secrets.token_bytes(32)
        self.proof=secrets.token_bytes(32)
        self.payload=b"synthetic recipient payload"
    def recipient(self,**overrides):
        return Recipient(SupportLedger(self.owner),**({"binding_key":self.binding,"receipt_key":self.proof,"authorize":lambda *_:True}|overrides))
    def adapter(self,**overrides):
        r=self.recipient()
        return SupportAdapter(SupportLedger(self.host),**({"binding_key":self.binding,"receipt_key":self.proof,"authorize":lambda *_:True,"deliver":r.deliver,"lookup":r.lookup}|overrides))
    def op(self,request="req-1",payload=None):
        return self.adapter().operation(request,self.payload if payload is None else payload)
    def count(self):
        with SupportLedger(self.owner).transaction() as db:
            return db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
    def test_accept_once_after_both_reopen(self):
        first=self.adapter().submit("req-1",self.payload)
        second=self.adapter().submit("req-1",self.payload)
        self.assertEqual(first,second)
        self.assertEqual(self.count(),1)
    def test_lost_response_after_recipient_commit(self):
        def lost(op,payload):
            self.recipient().deliver(op,payload)
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            self.adapter(deliver=lost).submit("req-1",self.payload)
        with self.assertRaises(Unavailable):
            self.adapter().submit("req-1",self.payload)
        self.assertEqual(self.adapter().reconcile("req-1",self.payload)["state"],"accepted")
        self.assertEqual(self.count(),1)
    def test_concurrent_recipient_replay_returns_same_receipt(self):
        op=self.op()
        with ThreadPoolExecutor(max_workers=8) as pool:
            receipts=list(pool.map(lambda _:self.recipient().deliver(op,self.payload),range(16)))
        self.assertTrue(all(x==receipts[0] for x in receipts))
        self.assertEqual(self.count(),1)
    def test_changed_payload_and_operation_binding(self):
        r=self.recipient()
        op=self.op()
        r.deliver(op,self.payload)
        with self.assertRaises(Unavailable):
            r.deliver(op,b"changed")
        with self.assertRaises(Unavailable):
            r.deliver(self.op(payload=b"changed"),b"changed")
        self.assertEqual(self.count(),1)
    def test_recipient_denial_both_actions(self):
        op=self.op()
        r=self.recipient(authorize=lambda *_:False)
        with self.assertRaises(Unavailable):
            r.deliver(op,self.payload)
        self.assertEqual(self.count(),0)
        self.recipient().deliver(op,self.payload)
        with self.assertRaises(Unavailable):
            r.lookup(op)
    def test_role_and_missing_state_fail_closed(self):
        with self.assertRaises(Unavailable):
            Recipient(SupportLedger(self.host),binding_key=self.binding,receipt_key=self.proof,authorize=lambda *_:True)
        (self.owner/"support.sqlite3").unlink()
        with self.assertRaises(Unavailable):
            self.recipient()
    def test_no_report_bytes_in_recipient_or_host(self):
        self.adapter().submit("req-1",self.payload)
        for directory in (self.host,self.owner):
            self.assertNotIn(self.payload,(directory/"support.sqlite3").read_bytes())
    def test_missing_receipt_never_fabricates_acceptance(self):
        with self.assertRaises(Unavailable):
            self.recipient().lookup(self.op())
        self.assertEqual(self.count(),0)
