"""Synthetic host adapter: no endpoint, credential discovery or report storage."""
import hashlib
import hmac
import json
from support_ledger import Unavailable, identifier

def mac(key, domain, values):
    if type(key) is not bytes or len(key) != 32:
        raise Unavailable("invalid synthetic key")
    data = json.dumps([domain, *values], ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hmac.new(key, data, hashlib.sha256).hexdigest()

class SupportAdapter:
    """Fixed host-owned scope and route. Callbacks are trusted test dependencies."""
    def __init__(self, ledger, *, binding_key, receipt_key, authorize, deliver, lookup):
        if type(binding_key) is not bytes or len(binding_key)!=32 or type(receipt_key) is not bytes or len(receipt_key)!=32 or binding_key==receipt_key:
            raise Unavailable("separate synthetic keys required")
        if not all(callable(x) for x in (authorize,deliver,lookup)):
            raise Unavailable("host callbacks required")
        self.ledger, self.binding_key, self.receipt_key = ledger,binding_key,receipt_key
        self.authorize,self.deliver,self.lookup = authorize,deliver,lookup
        self.scope,self.route = "synthetic-scope","private-support"

    def operation(self, request, payload):
        if not identifier(request) or type(payload) is not bytes or not 0<len(payload)<=65536:
            raise Unavailable("invalid synthetic operation")
        # Canonical reviewed bytes come from the product host. Never persist them.
        binding=mac(self.binding_key,"gc.support.binding.v1",[self.scope,request,self.route,payload.hex()])
        return (self.scope,request,self.route,binding)

    def verify(self, receipt, operation):
        if type(receipt) is not dict or set(receipt)!={"reference","proof"} or not identifier(receipt["reference"]) or type(receipt["proof"]) is not str or len(receipt["proof"])!=64:
            raise Unavailable("invalid receipt")
        reference,proof=receipt["reference"],receipt["proof"]
        expected=mac(self.receipt_key,"gc.support.receipt.v1",[*operation,reference])
        if not hmac.compare_digest(expected,proof):
            raise Unavailable("unverified receipt")
        return self.ledger.reconcile(*operation,reference,verify=lambda fields:fields==(*operation,reference))

    def submit(self, request, payload):
        operation=self.operation(request,payload)
        if self.authorize(operation,payload) is not True:
            raise Unavailable("denied")
        state=self.ledger.reserve(*operation)
        if state["state"]=="accepted":
            # Even a cached receipt is not published without fresh proof.
            return self.verify(self.lookup(operation),operation)
        if not state["admitted"]:
            raise Unavailable("reconciliation required")
        # Reservation has committed. Exceptions leave it pending.
        return self.verify(self.deliver(operation,payload),operation)

    def reconcile(self, request, payload):
        operation=self.operation(request,payload)
        if self.authorize(operation,payload) is not True:
            raise Unavailable("denied")
        return self.verify(self.lookup(operation),operation)
