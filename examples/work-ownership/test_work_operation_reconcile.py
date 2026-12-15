# SPDX-License-Identifier: Apache-2.0
import contextlib,hashlib,sqlite3,tempfile,unittest
from pathlib import Path
from work_operation_ledger import initialize,reserve,claim,record_verified_outcome,cancel_before_dispatch,Refused
from work_operation_recovery import recover
from work_operation_backup import backup,restore
from work_operation_reconcile import reconcile
def t(s):return hashlib.sha256(s.encode()).hexdigest()
A=t("actor");O=t("op");R=t("ref");P=t("proposal");E=t("evidence")
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.live=self.root/"source.db";initialize(self.live)
        self.old=self.root/"old.db";self.new=self.root/"new.db"
    def tearDown(self):self.tmp.cleanup()
    def reserved(self):return reserve(self.live,O,A,"plane",R,P)["ticket"]
    def snapshot_old(self):self.m1=backup(self.live,self.old)
    def snapshot_new(self):self.m2=backup(self.live,self.new)
    def compare(self,checkpoint=None):return reconcile(self.old,self.m1,self.new,self.m2,checkpoint or self.m2["checkpoint"])
    def unchanged(self):
        before=(self.old.read_bytes(),self.new.read_bytes())
        r=self.compare()
        self.assertEqual(before,(self.old.read_bytes(),self.new.read_bytes()))
        self.assertFalse(r["dispatch_allowed"]);self.assertFalse(r["activation_allowed"])
        self.assertNotIn(O,str(r));self.assertNotIn(R,str(r));return r
    def refused(self,reason,call):
        with self.assertRaisesRegex(Refused,"^"+reason+"$"):call()
    def test_empty_match_not_activation(self):
        self.snapshot_old();self.snapshot_new()
        self.assertEqual(self.unchanged()["status"],"matching_history")
    def test_unresolved_match_not_activation(self):
        self.reserved();self.snapshot_old();self.snapshot_new()
        r=self.unchanged();self.assertEqual(r["restored_unresolved"],1);self.assertEqual(r["authority_unresolved"],1)
    def test_authority_has_new_operation(self):
        self.snapshot_old();self.reserved();self.snapshot_new()
        r=self.unchanged();self.assertEqual(r["status"],"authority_ahead");self.assertEqual(r["additional_operations"],1)
    def test_reserved_to_dispatching(self):
        ticket=self.reserved();self.snapshot_old();claim(self.live,O,A,ticket);self.snapshot_new()
        r=self.unchanged();self.assertEqual(r["advanced_operations"],1);self.assertEqual(r["authority_unresolved"],1)
    def test_dispatch_to_commit(self):
        ticket=self.reserved();claim(self.live,O,A,ticket);self.snapshot_old()
        record_verified_outcome(self.live,O,A,ticket,"committed",E);self.snapshot_new()
        r=self.unchanged();self.assertEqual(r["status"],"authority_ahead");self.assertEqual(r["authority_unresolved"],0)
    def test_cancelled_reservation(self):
        ticket=self.reserved();self.snapshot_old();cancel_before_dispatch(self.live,O,A,ticket);self.snapshot_new()
        self.assertEqual(self.unchanged()["advanced_operations"],1)
    def test_recovery_receipt_advance(self):
        ticket=self.reserved();claim(self.live,O,A,ticket);self.snapshot_old()
        recover(self.live,O,t("reviewer"),E,lambda _:True,lambda q:{**q,"outcome":"committed","basis":"exact_owner_readback","writer_excluded":True,"owner_terminal":True})
        self.snapshot_new();r=self.unchanged();self.assertEqual(r["advanced_operations"],1);self.assertEqual(r["additional_receipts"],1)
    def test_rollback_checkpoint_refused(self):
        self.snapshot_old();self.reserved();self.snapshot_new()
        self.refused("authority_checkpoint_mismatch",lambda:self.compare(self.m1["checkpoint"]))
    def test_missing_operation_divergence(self):
        self.snapshot_new();self.reserved();self.snapshot_old()
        r=self.unchanged();self.assertEqual(r["status"],"divergent_history");self.assertEqual(r["missing_operations"],1)
    def test_phase_regression_divergence(self):
        ticket=self.reserved();self.snapshot_new();claim(self.live,O,A,ticket);self.snapshot_old()
        self.assertEqual(self.unchanged()["phase_conflicts"],1)
    def test_binding_change_divergence(self):
        self.reserved();self.snapshot_old()
        with contextlib.closing(sqlite3.connect(self.live,isolation_level=None)) as db:db.execute("UPDATE operations SET proposal=?",(t("different"),))
        self.snapshot_new();self.assertEqual(self.unchanged()["binding_conflicts"],1)
    def test_terminal_rewrite_divergence(self):
        ticket=self.reserved();claim(self.live,O,A,ticket);record_verified_outcome(self.live,O,A,ticket,"committed",E);self.snapshot_old()
        with contextlib.closing(sqlite3.connect(self.live,isolation_level=None)) as db:db.execute("UPDATE operations SET evidence=?",(t("other"),))
        self.snapshot_new();self.assertEqual(self.unchanged()["phase_conflicts"],1)
    def test_missing_receipt_divergence(self):
        ticket=self.reserved();claim(self.live,O,A,ticket)
        recover(self.live,O,t("reviewer"),E,lambda _:True,lambda q:{**q,"outcome":"committed","basis":"exact_owner_readback","writer_excluded":True,"owner_terminal":True})
        self.snapshot_old()
        with contextlib.closing(sqlite3.connect(self.live,isolation_level=None)) as db:db.execute("DELETE FROM recoveries")
        self.snapshot_new();self.assertEqual(self.unchanged()["receipt_conflicts"],1)
    def test_tampered_snapshot_refused(self):
        self.snapshot_old();self.snapshot_new();self.old.write_bytes(self.old.read_bytes()+b"x")
        self.refused("backup_integrity_failure",self.compare)
    def test_invalid_manifest(self):
        self.snapshot_old();self.snapshot_new();self.m1["unexpected"]="not allowed"
        self.refused("invalid_expected_manifest",self.compare)
    def test_unverified_sidecar(self):
        self.snapshot_old();self.snapshot_new();self.old.with_name("old.db-journal").touch()
        self.refused("unverified_sidecar",self.compare)
    def test_active_database_rejected(self):
        self.snapshot_old();self.snapshot_new();raw=self.live.read_bytes()
        self.old.write_bytes(raw);self.m1.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        self.refused("admission_mode_unverified",self.compare)
    def test_reconciled_database_stays_quarantined(self):
        self.reserved();self.snapshot_old();self.snapshot_new()
        self.unchanged();self.refused("store_quarantined",lambda:reserve(self.old,t("next"),A,"vikunja",R,P))
if __name__=="__main__":unittest.main()
