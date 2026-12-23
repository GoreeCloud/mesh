"""Fixed synthetic stdin bridge for cross-repository smoke tests only."""
import json
import secrets
import sys
import tempfile
from pathlib import Path
from support_ledger import SupportLedger, Unavailable
from support_adapter import SupportAdapter
from support_recipient import Recipient

def main():
    mode = sys.argv[1]
    if mode not in ("accepted", "lost", "denied", "forged"):
        raise Unavailable("unsupported scenario")
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise Unavailable("oversize input")
    envelope = json.loads(raw)
    kind = envelope["report"]["kind"]
    if kind not in ("bug-report", "feature-request", "feedback"):
        raise Unavailable("unsupported kind")
    if envelope["destination"] != {"id":"private-support","label":"Synthetic private support","visibility":"private"}:
        raise Unavailable("unexpected destination")
    if envelope["requestId"] != "synthetic-request" or envelope["report"]["fields"]["summary"] != "Synthetic "+kind or envelope["report"]["fields"]["description"] != "Synthetic description":
        raise Unavailable("synthetic input required")
    with tempfile.TemporaryDirectory() as directory:
        host, owner = Path(directory)/'host', Path(directory)/'recipient'
        host.mkdir(mode=0o700)
        owner.mkdir(mode=0o700)
        SupportLedger(host, initialize=True)
        Recipient.initialize(owner)
        binding, receipt_key = secrets.token_bytes(32), secrets.token_bytes(32)
        calls = []
        def recipient():
            return Recipient(SupportLedger(owner), binding_key=binding, receipt_key=receipt_key, authorize=lambda *_:True)
        def deliver(operation, payload):
            if payload != raw:
                raise Unavailable("payload changed")
            calls.append(operation)
            receipt = recipient().deliver(operation,payload)
            if mode == "lost":
                raise TimeoutError()
            if mode == "forged":
                return {**receipt,"proof":"0"*64}
            return receipt
        def adapter():
            return SupportAdapter(SupportLedger(host), binding_key=binding, receipt_key=receipt_key, authorize=lambda *_:mode!="denied", deliver=deliver, lookup=lambda op:recipient().lookup(op))
        request = envelope["requestId"]
        if mode == "accepted":
            result = adapter().submit(request,raw)
            if adapter().submit(request,raw)!=result or len(calls)!=1:
                raise Unavailable("duplicate admission")
            print(json.dumps({"requestId":request,"destinationId":"private-support","status":"accepted","reference":result["reference"]}))
        elif mode == "lost":
            try:
                adapter().submit(request,raw)
            except TimeoutError:
                pass
            else:
                raise Unavailable("expected lost response")
            try:
                adapter().submit(request,raw)
            except Unavailable:
                pass
            else:
                raise Unavailable("unexpected resend")
            if adapter().reconcile(request,raw)["state"]!="accepted" or len(calls)!=1:
                raise Unavailable("reconciliation failed")
            # Deliberately withhold the receipt from the UI: it cannot infer success.
            print(json.dumps({"status":"uncertain","reconciled":True,"deliveries":len(calls)}))
        else:
            try:
                adapter().submit(request,raw)
            except Unavailable:
                pass
            else:
                raise Unavailable("expected denial")
            if len(calls)!=(0 if mode=="denied" else 1):
                raise Unavailable("unexpected delivery count")
            print(json.dumps({"status":"denied" if mode=="denied" else "uncertain","deliveries":len(calls)}))

        with SupportLedger(owner).transaction() as db:
            count = db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
            if count != (0 if mode == "denied" else 1):
                raise Unavailable("unexpected durable acceptance count")

if __name__ == "__main__":
    main()
