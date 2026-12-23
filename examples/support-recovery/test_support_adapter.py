import secrets
import tempfile
import unittest
from pathlib import Path
from support_ledger import SupportLedger, Unavailable
from support_adapter import SupportAdapter, mac

class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ledger=SupportLedger(self.temp.name,initialize=True)
        self.binding=secrets.token_bytes(32)
        self.receipt=secrets.token_bytes(32)
        self.calls=[]
        self.receipts={}
        self.payload=b"synthetic reviewed bytes"
    def deliver(self,op,payload):
        self.calls.append(payload)
        r={"reference":"synthetic-receipt","proof":mac(self.receipt,"gc.support.receipt.v1",[*op,"synthetic-receipt"])}
        self.receipts[op]=r
        return r
    def make(self,**kwargs):
        return SupportAdapter(SupportLedger(self.temp.name),**({"binding_key":self.binding,"receipt_key":self.receipt,"authorize":lambda *_:True,"deliver":self.deliver,"lookup":lambda op:self.receipts.get(op)}|kwargs))
    def test_once_across_reopen_and_authenticated_cached_receipt(self):
        self.assertEqual(self.make().submit("request-1",self.payload)["state"],"accepted")
        self.assertEqual(self.make().submit("request-1",self.payload)["state"],"accepted")
        self.assertEqual(len(self.calls),1)
    def test_lost_response_reconciles_without_resend(self):
        def lost(op,payload):
            self.deliver(op,payload)
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            self.make(deliver=lost).submit("request-1",self.payload)
        with self.assertRaises(Unavailable):
            self.make().submit("request-1",self.payload)
        self.assertEqual(self.make().reconcile("request-1",self.payload)["state"],"accepted")
        self.assertEqual(len(self.calls),1)
    def test_denied_before_reservation(self):
        for decision in (False,1,None):
            with self.assertRaises(Unavailable):
                self.make(authorize=lambda *_:decision).submit("request-1",self.payload)
        self.assertEqual(self.calls,[])
        self.assertEqual(self.make().submit("request-1",self.payload)["state"],"accepted")
    def test_forged_receipt_never_accepts_or_resends(self):
        with self.assertRaises(Unavailable):
            self.make(deliver=lambda *_:{"reference":"forged","proof":"0"*64}).submit("request-1",self.payload)
        with self.assertRaises(Unavailable):
            self.make().submit("request-1",self.payload)
        with self.assertRaises(Unavailable):
            self.make().reconcile("request-1",self.payload)
        self.assertEqual(self.calls,[])
    def test_binding_conflict_and_revoked_authority(self):
        self.make().submit("request-1",self.payload)
        with self.assertRaises(Unavailable):
            self.make().submit("request-1",b"changed")
        with self.assertRaises(Unavailable):
            self.make(authorize=lambda *_:False).reconcile("request-1",self.payload)
        self.assertEqual(len(self.calls),1)
    def test_no_payload_in_database(self):
        self.make().submit("request-1",self.payload)
        self.assertNotIn(self.payload,(Path(self.temp.name)/"support.sqlite3").read_bytes())
    def test_bad_scope_receipt_and_bad_inputs(self):
        a=self.make()
        op=a.operation("request-1",self.payload)
        self.ledger.reserve(*op)
        forged={"reference":"receipt","proof":mac(self.receipt,"gc.support.receipt.v1",["other-scope",*op[1:],"receipt"])}
        with self.assertRaises(Unavailable):
            a.verify(forged,op)
        for payload in (b"",b"x"*65537,"text"):
            with self.assertRaises(Unavailable):
                a.submit("request-2",payload)
        with self.assertRaises(Unavailable):
            self.make(receipt_key=self.binding)
