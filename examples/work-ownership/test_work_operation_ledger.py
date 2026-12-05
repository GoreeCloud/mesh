# SPDX-License-Identifier: Apache-2.0
import contextlib, hashlib, multiprocessing as mp, os, sqlite3, tempfile, unittest
from pathlib import Path
from work_operation_ledger import initialize,reserve,claim,cancel_before_dispatch,record_verified_outcome,status,Refused
def t(s): return hashlib.sha256(s.encode()).hexdigest()
A=t("fictional actor");B=t("different fictional actor");R=t("fictional reference");P=t("fictional proposal");E=t("synthetic verified evidence")
def worker(path,key,gate,queue):
    gate.wait()
    try: queue.put(reserve(Path(path),t(key),A,"plane",t(key+"-ref"),P)["status"])
    except Refused as e: queue.put(str(e))
def crash_after_claim(path,operation,ticket):
    claim(Path(path),operation,A,ticket);os._exit(0)
class Ledger(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"operations.db";initialize(self.path)
    def tearDown(self):self.tmp.cleanup()
    def reserve(self,op="a",actor=A,service="plane",ref=R,proposal=P):
        return reserve(self.path,t(op),actor,service,ref,proposal)
    def refuses(self,reason,fn):
        with self.assertRaisesRegex(Refused,"^"+reason+"$"):fn()
    def test_reserve_does_not_dispatch(self):
        self.assertFalse(self.reserve()["dispatch_allowed"])
    def test_same_operation_never_reissues_ticket(self):
        self.reserve();r=self.reserve();self.assertFalse(r["dispatch_allowed"]);self.assertNotIn("ticket",r)
    def test_identity_mismatch(self):
        self.reserve();self.refuses("operation_identity_conflict",lambda:self.reserve(actor=B))
        self.refuses("operation_identity_conflict",lambda:self.reserve(service="vikunja"))
    def test_global_fence(self):
        self.reserve();self.refuses("unresolved_operation",lambda:self.reserve("b",service="vikunja",ref=t("other")))
    def test_claim_once(self):
        ticket=self.reserve()["ticket"];self.assertTrue(claim(self.path,t("a"),A,ticket)["dispatch_allowed"])
        self.refuses("dispatch_not_admitted",lambda:claim(self.path,t("a"),A,ticket))
    def test_wrong_actor_or_ticket(self):
        ticket=self.reserve()["ticket"]
        self.refuses("dispatch_not_admitted",lambda:claim(self.path,t("a"),B,ticket))
        self.refuses("dispatch_not_admitted",lambda:claim(self.path,t("a"),A,t("wrong")))
    def test_cancel_before_dispatch(self):
        ticket=self.reserve()["ticket"];cancel_before_dispatch(self.path,t("a"),A,ticket)
        self.assertEqual(self.reserve("b")["status"],"reserved")
    def test_no_cancel_after_dispatch(self):
        ticket=self.reserve()["ticket"];claim(self.path,t("a"),A,ticket)
        self.refuses("cancel_not_admitted",lambda:cancel_before_dispatch(self.path,t("a"),A,ticket))
    def test_committed_replay_requires_readback(self):
        ticket=self.reserve()["ticket"];claim(self.path,t("a"),A,ticket)
        record_verified_outcome(self.path,t("a"),A,ticket,"committed",E)
        self.assertEqual(self.reserve()["status"],"committed")
        self.refuses("reference_requires_owner_readback",lambda:self.reserve("b",service="vikunja"))
    def test_verified_no_write_allows_new_operation(self):
        ticket=self.reserve()["ticket"];claim(self.path,t("a"),A,ticket)
        record_verified_outcome(self.path,t("a"),A,ticket,"no_write",E)
        self.assertEqual(self.reserve("b")["status"],"reserved")
    def test_unknown_outcome_cannot_clear_fence(self):
        ticket=self.reserve()["ticket"];claim(self.path,t("a"),A,ticket)
        self.refuses("unverified_outcome",lambda:record_verified_outcome(self.path,t("a"),A,ticket,"unknown",E))
        self.refuses("unresolved_operation",lambda:self.reserve("b"))
    def test_no_completion_without_dispatch(self):
        ticket=self.reserve()["ticket"]
        self.refuses("outcome_not_admitted",lambda:record_verified_outcome(self.path,t("a"),A,ticket,"committed",E))
    def test_crash_fence_persists(self):
        ticket=self.reserve()["ticket"]
        p=mp.get_context("spawn").Process(target=crash_after_claim,args=(str(self.path),t("a"),ticket));p.start();p.join(8)
        if p.is_alive():p.terminate();p.join();self.fail("child timed out")
        self.assertEqual(p.exitcode,0);self.assertEqual(status(self.path)["dispatching"],1)
        self.refuses("unresolved_operation",lambda:self.reserve("b"))
    def test_two_processes_one_reservation(self):
        ctx=mp.get_context("spawn");gate=ctx.Event();q=ctx.Queue();ps=[ctx.Process(target=worker,args=(str(self.path),x,gate,q)) for x in ("a","b")]
        for p in ps:p.start()
        gate.set()
        try:
            results=sorted(q.get(timeout=8) for _ in ps);self.assertEqual(results,["reserved","unresolved_operation"])
        finally:
            for p in ps:
                p.join(5)
                if p.is_alive():p.terminate();p.join()
        self.assertEqual(status(self.path)["reserved"],1)
    def test_missing_store_not_recreated(self):
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):self.reserve()
        self.assertFalse(self.path.exists())
    def test_symlink_database_refused(self):
        moved=self.path.with_name("other");self.path.rename(moved);self.path.symlink_to(moved)
        self.refuses("unsafe_fixture_database",self.reserve)
    def test_opaque_tags_only(self):
        self.refuses("invalid_opaque_tag",lambda:self.reserve(ref="plaintext"))
    def test_database_has_only_coordination_metadata(self):
        self.reserve()
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            fields={r[1] for r in db.execute("PRAGMA table_info(operations)")}
            self.assertEqual(fields,{"operation","actor","service","reference","proposal","ticket_hash","phase","evidence"})
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
if __name__=="__main__": unittest.main()
