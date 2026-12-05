# SPDX-License-Identifier: Apache-2.0
"""Disposable authenticated checkpoint chain; independent anchor required."""
import hashlib
import hmac
import json
from copy import deepcopy
from threading import Lock
from work_operation_ledger import require,tag
from work_operation_backup import manifest_valid
from work_operation_reconcile import reconcile

DOMAIN=b"goreecloud.mesh.work-authority.fixture.v1\x00"
FIELDS={"schema","authority","epoch","sequence","previous","manifest","mac"}
MAX_SEQUENCE=2**53-1
ZERO="0"*64

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")

def key_valid(key):
    require(type(key) is bytes and len(key)==32,"invalid_fixture_key")

def receipt_hash(receipt):
    return hashlib.sha256(canonical(receipt)).hexdigest()

def receipt_valid(receipt,key,authority,epoch):
    key_valid(key);tag(authority);tag(epoch)
    require(isinstance(receipt,dict) and set(receipt)==FIELDS,"invalid_checkpoint_receipt")
    require(type(receipt["schema"]) is int and receipt["schema"]==1,"invalid_checkpoint_schema")
    require(receipt["authority"]==authority and receipt["epoch"]==epoch,"checkpoint_scope_mismatch")
    seq=receipt["sequence"]
    require(type(seq) is int and 1<=seq<=MAX_SEQUENCE,"invalid_checkpoint_sequence")
    tag(receipt["previous"]);tag(receipt["mac"])
    require((seq==1)==(receipt["previous"]==ZERO),"invalid_checkpoint_parent")
    require(manifest_valid(receipt["manifest"]),"invalid_checkpoint_manifest")
    body={k:v for k,v in receipt.items() if k!="mac"}
    actual=hmac.new(key,DOMAIN+canonical(body),hashlib.sha256).hexdigest()
    require(hmac.compare_digest(actual,receipt["mac"]),"checkpoint_authentication_failed")
    return {"authority":authority,"epoch":epoch,"sequence":seq,"receipt_hash":receipt_hash(receipt)}

def valid_anchor(anchor,authority,epoch):
    require(isinstance(anchor,dict) and set(anchor)=={"authority","epoch","sequence","receipt_hash"},"invalid_independent_anchor")
    require(anchor["authority"]==authority and anchor["epoch"]==epoch,"anchor_scope_mismatch")
    seq=anchor["sequence"]
    require(type(seq) is int and 0<=seq<=MAX_SEQUENCE,"invalid_anchor_sequence")
    tag(anchor["receipt_hash"])
    require((seq==0)==(anchor["receipt_hash"]==ZERO),"invalid_anchor_digest")
    return dict(anchor)

def issue_next(key,authority,epoch,anchor,manifest):
    """Trusted signer only; custody and manifest authenticity are external gates."""
    key_valid(key);tag(authority);tag(epoch)
    head=valid_anchor(anchor,authority,epoch)
    require(head["sequence"]<MAX_SEQUENCE,"checkpoint_sequence_exhausted")
    require(manifest_valid(manifest),"invalid_checkpoint_manifest")
    body={"schema":1,"authority":authority,"epoch":epoch,"sequence":head["sequence"]+1,
          "previous":head["receipt_hash"],"manifest":deepcopy(manifest)}
    return {**body,"mac":hmac.new(key,DOMAIN+canonical(body),hashlib.sha256).hexdigest()}

class IndependentAnchorFixture:
    """Simulates external trusted CAS; memory only, NOT durable custody."""
    def __init__(self,authority,epoch):
        tag(authority);tag(epoch)
        self._head={"authority":authority,"epoch":epoch,"sequence":0,"receipt_hash":ZERO}
        self._lock=Lock()
    def read(self):
        with self._lock:return dict(self._head)
    def advance(self,expected,successor):
        with self._lock:
            authority,epoch=self._head["authority"],self._head["epoch"]
            expected=valid_anchor(expected,authority,epoch)
            successor=valid_anchor(successor,authority,epoch)
            require(successor["sequence"]==expected["sequence"]+1,"invalid_anchor_advance")
            if expected!=self._head:return False
            self._head=successor;return True

def admit_checkpoint(receipt,key,authority,epoch,read_anchor,compare_and_swap):
    """Trust the independent anchor adapter to provide atomic durable CAS.

    The adapter receives no database contents or secret. No automatic retries.
    Production must additionally verify the signer is authorized and the
    source manifest is authoritative before any advancement.
    """
    proposed=receipt_valid(receipt,key,authority,epoch)
    current=valid_anchor(read_anchor(),authority,epoch)
    if proposed==current:
        return {"status":"already_current","sequence":current["sequence"],"dispatch_allowed":False}
    require(proposed["sequence"]==current["sequence"]+1 and receipt["previous"]==current["receipt_hash"],
            "checkpoint_not_successor")
    try:
        applied=compare_and_swap(dict(current),dict(proposed))
    except Exception:
        return {"status":"anchor_outcome_uncertain","dispatch_allowed":False}
    if applied is not True:
        return {"status":"anchor_advance_unverified","dispatch_allowed":False}
    try:
        observed=valid_anchor(read_anchor(),authority,epoch)
    except Exception:
        return {"status":"anchor_outcome_uncertain","dispatch_allowed":False}
    if observed!=proposed:
        return {"status":"anchor_outcome_uncertain","dispatch_allowed":False}
    return {"status":"advanced","sequence":observed["sequence"],"dispatch_allowed":False}

def reconcile_current(restored,restored_manifest,authority_snapshot,receipt,key,authority,epoch,read_anchor):
    # Snapshot the receipt to prevent caller mutation across checks.
    receipt=deepcopy(receipt)
    proposed=receipt_valid(receipt,key,authority,epoch)
    current=valid_anchor(read_anchor(),authority,epoch)
    require(current==proposed,"checkpoint_not_current")
    result=reconcile(restored,restored_manifest,authority_snapshot,receipt["manifest"],receipt["manifest"]["checkpoint"])
    require(valid_anchor(read_anchor(),authority,epoch)==current,"anchor_changed_during_reconciliation")
    return {**result,"checkpoint_authentication":"verified_fixture","anchor_sequence":current["sequence"]}
