"""Synthetic recipient acceptance records only; not a report storage service."""
import hmac
import secrets
from support_ledger import SupportLedger, Unavailable
from support_adapter import mac

class Recipient:
    def __init__(self, ledger, *, binding_key, receipt_key, authorize):
        if type(binding_key) is not bytes or len(binding_key)!=32 or type(receipt_key) is not bytes or len(receipt_key)!=32 or binding_key==receipt_key or not callable(authorize):
            raise Unavailable("invalid synthetic recipient configuration")
        self.ledger,self.binding_key,self.receipt_key,self.authorize=ledger,binding_key,receipt_key,authorize
        # Domain marker prevents accidental use of coordinator state as recipient state.
        with ledger.transaction() as db:
            if db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='recipient_role'").fetchone() is None:
                raise Unavailable("recipient role not initialized")
            if db.execute("SELECT role FROM recipient_role").fetchall()!=[("synthetic-recipient-v1",)]:
                raise Unavailable("incorrect recipient role")

    @staticmethod
    def initialize(directory):
        ledger=SupportLedger(directory,initialize=True)
        with ledger.transaction() as db:
            db.execute("CREATE TABLE recipient_role (role TEXT NOT NULL)")
            db.execute("INSERT INTO recipient_role VALUES('synthetic-recipient-v1')")
        return ledger

    def check(self, operation, action):
        if type(operation) is not tuple or len(operation)!=4:
            raise Unavailable("invalid operation")
        self.ledger.validate(*operation)
        if operation[0]!="synthetic-scope" or operation[2]!="private-support" or self.authorize(action,operation) is not True:
            raise Unavailable("recipient authorization denied")

    def receipt(self, operation, reference):
        return {"reference":reference,"proof":mac(self.receipt_key,"gc.support.receipt.v1",[*operation,reference])}

    def deliver(self, operation, payload):
        self.check(operation,"deliver")
        scope,request,route,binding=operation
        if type(payload) is not bytes or not 0<len(payload)<=65536:
            raise Unavailable("invalid payload")
        expected=mac(self.binding_key,"gc.support.binding.v1",[scope,request,route,payload.hex()])
        if not hmac.compare_digest(expected,binding):
            raise Unavailable("payload binding mismatch")
        with self.ledger.transaction() as db:
            row=db.execute("SELECT route,binding,state,reference FROM requests WHERE scope=? AND request=?",(scope,request)).fetchone()
            if row is not None:
                if row[:3]!=(route,binding,"accepted"):
                    raise Unavailable("recipient binding conflict")
                reference=row[3]
            else:
                if db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]>=1000:
                    raise Unavailable("recipient capacity reached")
                reference=secrets.token_hex(24)
                # This row is the entire synthetic side effect. No external action is claimed.
                db.execute("INSERT INTO requests VALUES(?,?,?,?,'accepted',?)",(*operation,reference))
        return self.receipt(operation,reference)

    def lookup(self, operation):
        self.check(operation,"lookup")
        scope,request,route,binding=operation
        with self.ledger.transaction() as db:
            row=db.execute("SELECT route,binding,state,reference FROM requests WHERE scope=? AND request=?",(scope,request)).fetchone()
            if row is None or row[:3]!=(route,binding,"accepted"):
                raise Unavailable("recipient receipt unavailable")
        return self.receipt(operation,row[3])
