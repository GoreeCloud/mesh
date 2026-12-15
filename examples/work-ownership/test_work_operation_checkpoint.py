# SPDX-License-Identifier: Apache-2.0
import hashlib,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from copy import deepcopy
from work_operation_ledger import initialize,reserve,Refused
from work_operation_backup import backup
from work_operation_checkpoint import (
    IndependentAnchorFixture,issue_next,receipt_valid,admit_checkpoint,reconcile_current,MAX_SEQUENCE,ZERO
)
def t(s):return hashlib.sha256(s.encode()).hexdigest()
# Fictional deterministic test key, never a deployment credential.
KEY=bytes(range(32));AUTH=t("fixture authority");EPOCH=t("fixture epoch")
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.live=self.root/"source.db";initialize(self.live)
        self.old=self.root/"old.db";self.m1=backup(self.live,self.old)
        self.anchor=IndependentAnchorFixture(AUTH,EPOCH)
    def tearDown(self):self.tmp.cleanup()
    def issue(self,manifest=None,anchor=None):
        return issue_next(KEY,AUTH,EPOCH,anchor or self.anchor.read(),manifest or self.m1)
    def advance(self,r,read=None,cas=None):
        return admit_checkpoint(r,KEY,AUTH,EPOCH,read or self.anchor.read,cas or self.anchor.advance)
    def refused(self,reason,fn):
        with self.assertRaisesRegex(Refused,"^"+reason+"$"):fn()
    def test_first_checkpoint(self):
        r=self.issue();self.assertEqual(r["sequence"],1);self.assertEqual(r["previous"],ZERO)
        self.assertEqual(self.advance(r)["status"],"advanced")
    def test_exact_replay_no_new_transition(self):
        r=self.issue();self.advance(r)
        result=self.advance(r,cas=lambda *_:self.fail("replay attempted CAS"))
        self.assertEqual(result["status"],"already_current")
    def test_older_signed_receipt_refused(self):
        r=self.issue();self.advance(r);self.advance(self.issue())
        self.refused("checkpoint_not_successor",lambda:self.advance(r))
    def test_valid_signed_fork_refused(self):
        a=self.issue();reserve(self.live,t("op"),t("actor"),"plane",t("ref"),t("proposal"))
        b=self.issue(backup(self.live,self.root/"later.db"));self.advance(a)
        self.refused("checkpoint_not_successor",lambda:self.advance(b))
    def test_wrong_parent_refused(self):
        first=self.issue();self.advance(first)
        fake={**self.anchor.read(),"receipt_hash":t("wrong")}
        r=self.issue(anchor=fake)
        self.refused("checkpoint_not_successor",lambda:self.advance(r))
    def test_skipped_sequence_refused(self):
        r=self.issue(anchor={**self.anchor.read(),"sequence":4,"receipt_hash":t("fake")})
        self.refused("checkpoint_not_successor",lambda:self.advance(r))
    def test_tampered_manifest_refused(self):
        r=self.issue();r["manifest"]["checkpoint"]=t("tampered")
        self.refused("checkpoint_authentication_failed",lambda:self.advance(r))
    def test_bad_mac(self):
        r=self.issue();r["mac"]=t("fake")
        self.refused("checkpoint_authentication_failed",lambda:self.advance(r))
    def test_wrong_key(self):
        r=issue_next(b"x"*32,AUTH,EPOCH,self.anchor.read(),self.m1)
        self.refused("checkpoint_authentication_failed",lambda:self.advance(r))
    def test_wrong_authority(self):
        r=self.issue();r["authority"]=t("other")
        self.refused("checkpoint_scope_mismatch",lambda:self.advance(r))
    def test_wrong_epoch(self):
        r=self.issue();r["epoch"]=t("other")
        self.refused("checkpoint_scope_mismatch",lambda:self.advance(r))
    def test_strict_fields_and_types(self):
        r=self.issue();r["extra"]="private"
        self.refused("invalid_checkpoint_receipt",lambda:self.advance(r))
        r=self.issue();r["sequence"]=True
        self.refused("invalid_checkpoint_sequence",lambda:self.advance(r))
    def test_sequence_exhaustion(self):
        self.refused("checkpoint_sequence_exhausted",lambda:self.issue(anchor={**self.anchor.read(),"sequence":MAX_SEQUENCE,"receipt_hash":t("end")}))
    def test_cas_refusal_not_retried(self):
        calls=[]
        r=self.advance(self.issue(),cas=lambda *a:calls.append(a) or False)
        self.assertEqual(r["status"],"anchor_advance_unverified");self.assertEqual(len(calls),1)
    def test_cas_exception_uncertain_no_retry(self):
        def fail(*args):raise TimeoutError()
        self.assertEqual(self.advance(self.issue(),cas=fail)["status"],"anchor_outcome_uncertain")
    def test_claimed_cas_without_readback(self):
        self.assertEqual(self.advance(self.issue(),cas=lambda *_:True)["status"],"anchor_outcome_uncertain")
    def test_readback_failure_uncertain(self):
        calls=[]
        def read():
            calls.append(True)
            if len(calls)>1:raise TimeoutError()
            return self.anchor.read()
        self.assertEqual(self.advance(self.issue(),read=read)["status"],"anchor_outcome_uncertain")
    def test_parallel_cas_only_one_wins(self):
        a=self.issue();reserve(self.live,t("op"),t("actor"),"plane",t("ref"),t("proposal"));b=self.issue(backup(self.live,self.root/"later.db"))
        def attempt(r):
            try:return self.advance(r)["status"]
            except Refused:return "refused"
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,(a,b)))
        self.assertEqual(results.count("advanced"),1)
        self.assertEqual(self.anchor.read()["sequence"],1)
    def test_verified_current_reconciliation(self):
        r=self.issue();self.advance(r)
        result=reconcile_current(self.old,self.m1,self.old,r,KEY,AUTH,EPOCH,self.anchor.read)
        self.assertEqual(result["status"],"matching_history");self.assertFalse(result["activation_allowed"]);self.assertFalse(result["dispatch_allowed"])
        self.assertNotIn(r["mac"],str(result))
    def test_stale_current_reconciliation(self):
        r=self.issue();self.advance(r);self.advance(self.issue())
        self.refused("checkpoint_not_current",lambda:reconcile_current(self.old,self.m1,self.old,r,KEY,AUTH,EPOCH,self.anchor.read))
    def test_anchor_changes_during_reconciliation(self):
        r=self.issue();self.advance(r);calls=[]
        def read():
            calls.append(True)
            if len(calls)==2:self.advance(self.issue())
            return self.anchor.read()
        self.refused("anchor_changed_during_reconciliation",lambda:reconcile_current(self.old,self.m1,self.old,r,KEY,AUTH,EPOCH,read))
    def test_snapshot_bytes_bound_to_receipt(self):
        r=self.issue();self.advance(r);self.old.write_bytes(self.old.read_bytes()+b"x")
        self.refused("backup_integrity_failure",lambda:reconcile_current(self.old,self.m1,self.old,r,KEY,AUTH,EPOCH,self.anchor.read))
    def test_anchor_missing_refuses(self):
        self.refused("invalid_independent_anchor",lambda:self.advance(self.issue(),read=lambda:None))
    def test_uncertain_committed_cas_can_be_read_back(self):
        r=self.issue()
        def commit_then_fail(a,b):
            self.anchor.advance(a,b);raise TimeoutError()
        self.assertEqual(self.advance(r,cas=commit_then_fail)["status"],"anchor_outcome_uncertain")
        self.assertEqual(self.advance(r)["status"],"already_current")
if __name__=="__main__":unittest.main()
