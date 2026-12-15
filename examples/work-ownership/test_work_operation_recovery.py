# SPDX-License-Identifier: Apache-2.0
import contextlib,hashlib,sqlite3,tempfile,unittest
from pathlib import Path
from work_operation_ledger import initialize,reserve,claim,status,Refused,record_verified_outcome,cancel_before_dispatch
from work_operation_recovery import recover
def t(s):return hashlib.sha256(s.encode()).hexdigest()
OP=t("operation");ACTOR=t("actor");REVIEWER=t("reviewer");REF=t("reference");PROP=t("proposal");E=t("evidence")
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"fixture.db";initialize(self.path)
        self.ticket=reserve(self.path,OP,ACTOR,"plane",REF,PROP)["ticket"]
        self.calls=0
    def tearDown(self): self.tmp.cleanup()
    def authorize(self,request):return request["reviewer"]==REVIEWER
    def proof(self,request,**kw):
        self.calls+=1
        outcome,basis=("no_write","reservation_never_dispatched") if request["phase"]=="reserved" else ("committed","exact_owner_readback")
        return {**request,"outcome":outcome,"basis":basis,"writer_excluded":True,"owner_terminal":True,**kw}
    def run_recovery(self,verify=None,reviewer=REVIEWER,evidence=E,authorize=None):
        return recover(self.path,OP,reviewer,evidence,authorize or self.authorize,verify or self.proof)
    def dispatch(self):claim(self.path,OP,ACTOR,self.ticket)
    def refused(self,reason,call):
        with self.assertRaisesRegex(Refused,"^"+reason+"$"):call()
    def fenced(self):
        self.refused("unresolved_operation",lambda:reserve(self.path,t("next"),ACTOR,"vikunja",t("other"),PROP))
    def test_lost_reserved_ticket_recovery(self):
        result=self.run_recovery()
        self.assertEqual(result["status"],"no_write");self.assertFalse(result["dispatch_allowed"])
        self.refused("dispatch_not_admitted",lambda:claim(self.path,OP,ACTOR,self.ticket))
        self.assertEqual(reserve(self.path,t("next"),ACTOR,"vikunja",REF,PROP)["status"],"reserved")
    def test_lost_dispatched_ticket_verified_commit(self):
        self.dispatch();result=self.run_recovery()
        self.assertEqual(result["status"],"committed");self.assertFalse(result["dispatch_allowed"])
        self.refused("reference_requires_owner_readback",lambda:reserve(self.path,t("next"),ACTOR,"vikunja",REF,PROP))
    def test_authoritative_terminal_no_write(self):
        self.dispatch();result=self.run_recovery(lambda q:self.proof(q,outcome="no_write",basis="authoritative_terminal_no_write"))
        self.assertEqual(result["status"],"no_write")
        self.assertEqual(reserve(self.path,t("next"),ACTOR,"vikunja",REF,PROP)["status"],"reserved")
    def test_denied_operator_does_not_verify(self):
        self.refused("recovery_not_authorized",lambda:self.run_recovery(reviewer=t("untrusted")))
        self.assertEqual(self.calls,0);self.fenced()
    def test_authorization_must_be_boolean_true(self):
        self.refused("recovery_not_authorized",lambda:self.run_recovery(authorize=lambda _:1));self.fenced()
    def test_no_proof(self):
        self.dispatch();self.refused("recovery_evidence_unverified",lambda:self.run_recovery(lambda _:None));self.fenced()
    def test_writer_not_excluded(self):
        self.dispatch();self.refused("writer_or_owner_outcome_unverified",lambda:self.run_recovery(lambda q:self.proof(q,writer_excluded=False)));self.fenced()
    def test_owner_not_terminal(self):
        self.dispatch();self.refused("writer_or_owner_outcome_unverified",lambda:self.run_recovery(lambda q:self.proof(q,owner_terminal=False)));self.fenced()
    def test_absence_not_proof(self):
        self.dispatch();self.refused("invalid_recovery_basis",lambda:self.run_recovery(lambda q:self.proof(q,outcome="no_write",basis="not_found")));self.fenced()
    def test_binding_checks(self):
        self.dispatch()
        for field in ("operation","actor","service","reference","proposal","phase","reviewer","evidence"):
            with self.subTest(field=field):
                self.refused("recovery_binding_mismatch",lambda:self.run_recovery(lambda q:self.proof(q,**{field:t("different")})))
        self.fenced()
    def test_reserved_commit_refused(self):
        self.refused("invalid_recovery_basis",lambda:self.run_recovery(lambda q:self.proof(q,outcome="committed",basis="exact_owner_readback")));self.fenced()
    def test_dispatch_reservation_basis_refused(self):
        self.dispatch();self.refused("invalid_recovery_basis",lambda:self.run_recovery(lambda q:self.proof(q,outcome="no_write",basis="reservation_never_dispatched")));self.fenced()
    def test_unknown_outcome_refused(self):
        self.dispatch();self.refused("invalid_recovery_basis",lambda:self.run_recovery(lambda q:self.proof(q,outcome="unknown")));self.fenced()
    def test_extra_proof_field_refused(self):
        self.refused("recovery_evidence_unverified",lambda:self.run_recovery(lambda q:self.proof(q,unexpected="data")));self.fenced()
    def test_same_receipt_replayed_without_fresh_verification(self):
        self.run_recovery();r=self.run_recovery()
        self.assertTrue(r["reused"]);self.assertFalse(r["dispatch_allowed"]);self.assertEqual(self.calls,1)
    def test_terminal_recovery_rejects_different_evidence(self):
        self.run_recovery();self.refused("terminal_operation",lambda:self.run_recovery(evidence=t("different")))
    def test_replay_requires_authorization(self):
        self.run_recovery();self.refused("recovery_not_authorized",lambda:self.run_recovery(authorize=lambda _:False))
    def test_original_worker_cannot_complete_after_recovery(self):
        self.dispatch();self.run_recovery()
        self.refused("outcome_not_admitted",lambda:record_verified_outcome(self.path,OP,ACTOR,self.ticket,"committed",E))
    def test_normal_terminal_not_recoverable(self):
        cancel_before_dispatch(self.path,OP,ACTOR,self.ticket)
        self.refused("terminal_operation",self.run_recovery)
    def test_failed_verifier_rolls_back(self):
        def bad(_):raise RuntimeError("fictional verification failure")
        with self.assertRaises(RuntimeError):self.run_recovery(bad)
        self.fenced()
    def test_receipt_and_phase_atomic(self):
        self.dispatch();self.run_recovery()
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            row=db.execute("SELECT operation,reviewer,evidence,previous_phase,outcome,basis FROM recoveries").fetchone()
            self.assertEqual(row,(OP,REVIEWER,E,"dispatching","committed","exact_owner_readback"))
            self.assertEqual(db.execute("SELECT phase,evidence FROM operations").fetchone(),("committed",E))
    def test_receipt_insert_failure_retains_fence(self):
        self.dispatch()
        with contextlib.closing(sqlite3.connect(self.path,isolation_level=None)) as db:
            db.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON recoveries BEGIN SELECT RAISE(ABORT,'fixture receipt failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.run_recovery()
        self.assertEqual(status(self.path)["dispatching"],1);self.fenced()
    def test_concurrent_recovery_only_one_transition(self):
        from concurrent.futures import ThreadPoolExecutor
        self.dispatch()
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows=list(pool.map(lambda _:self.run_recovery(),range(2)))
        self.assertEqual(sorted(r["reused"] for r in rows),[False,True]);self.assertEqual(self.calls,1)
    def test_legacy_store_refused_no_migration(self):
        with contextlib.closing(sqlite3.connect(self.path,isolation_level=None)) as db:db.execute("PRAGMA user_version=1")
        self.refused("unsupported_schema",self.run_recovery)
if __name__=="__main__":unittest.main()
