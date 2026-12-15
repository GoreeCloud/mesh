# SPDX-License-Identifier: Apache-2.0
import contextlib,hashlib,multiprocessing as mp,os,sqlite3,tempfile,unittest
from pathlib import Path
from work_operation_ledger import initialize,reserve,claim,status,record_verified_outcome,cancel_before_dispatch,Refused
from work_operation_recovery import recover
from work_operation_backup import backup,restore,checkpoint,private_read
def t(value):return hashlib.sha256(value.encode()).hexdigest()
OP=t("operation"); ACTOR=t("actor"); REF=t("reference"); PROP=t("proposal"); E=t("evidence")
def interrupted_backup(source,destination,after_link):
    original=os.link
    def interrupted(*args,**kwargs):
        if after_link: original(*args,**kwargs)
        os._exit(17)
    os.link=interrupted
    backup(Path(source),Path(destination))

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.source=self.root/"active.db";self.saved=self.root/"backup.db";self.restored=self.root/"restore.db";initialize(self.source)
    def tearDown(self):self.tmp.cleanup()
    def reserve(self,path=None):
        return reserve(path or self.source,OP,ACTOR,"plane",REF,PROP)
    def refuses(self,reason,fn):
        with self.assertRaisesRegex(Refused,"^"+reason+"$"):fn()
    def save(self):return backup(self.source,self.saved)
    def restore(self,m,current=None):return restore(self.saved,self.restored,m,current)
    def test_clean_matching_backup_stays_quarantined(self):
        m=self.save();r=self.restore(m,checkpoint(self.source))
        self.assertEqual(r,{"status":"quarantined","dispatch_allowed":False,"freshness":"matches_checkpoint","unresolved":0})
        self.refuses("store_quarantined",lambda:self.reserve(self.restored))
    def test_backup_itself_cannot_dispatch(self):
        self.save();self.refuses("store_quarantined",lambda:self.reserve(self.saved))
    def test_unknown_freshness_stays_quarantined(self):
        r=self.restore(self.save());self.assertEqual(r["freshness"],"unknown");self.refuses("store_quarantined",lambda:self.reserve(self.restored))
    def test_stale_empty_backup_cannot_replay(self):
        m=self.save();ticket=self.reserve()["ticket"];claim(self.source,OP,ACTOR,ticket)
        record_verified_outcome(self.source,OP,ACTOR,ticket,"committed",E)
        r=self.restore(m,checkpoint(self.source));self.assertEqual(r["freshness"],"checkpoint_mismatch")
        self.refuses("store_quarantined",lambda:self.reserve(self.restored))
    def test_stale_reservation_ticket_cannot_dispatch(self):
        ticket=self.reserve()["ticket"];m=self.save();claim(self.source,OP,ACTOR,ticket)
        r=self.restore(m,checkpoint(self.source));self.assertEqual(r["freshness"],"checkpoint_mismatch")
        self.refuses("store_quarantined",lambda:claim(self.restored,OP,ACTOR,ticket))
    def test_unresolved_dispatch_preserved(self):
        ticket=self.reserve()["ticket"];claim(self.source,OP,ACTOR,ticket)
        r=self.restore(self.save(),checkpoint(self.source));self.assertEqual(r["unresolved"],1)
        self.refuses("store_quarantined",lambda:record_verified_outcome(self.restored,OP,ACTOR,ticket,"committed",E))
        self.refuses("store_quarantined",lambda:recover(self.restored,OP,t("reviewer"),E,lambda _:True,lambda _:None))
        with contextlib.closing(sqlite3.connect(self.restored)) as db:self.assertEqual(db.execute("SELECT phase FROM operations").fetchone()[0],"dispatching")
    def test_restored_reservation_cannot_cancel(self):
        ticket=self.reserve()["ticket"];self.restore(self.save())
        self.refuses("store_quarantined",lambda:cancel_before_dispatch(self.restored,OP,ACTOR,ticket))
    def test_recovery_receipt_preserved(self):
        self.reserve()
        recover(self.source,OP,t("reviewer"),E,lambda _:True,lambda q:{**q,"outcome":"no_write","basis":"reservation_never_dispatched","writer_excluded":True,"owner_terminal":True})
        self.restore(self.save(),checkpoint(self.source))
        with contextlib.closing(sqlite3.connect(self.restored)) as db:
            self.assertEqual(db.execute("SELECT outcome,basis FROM recoveries").fetchall(),[("no_write","reservation_never_dispatched")])
    def test_source_unchanged(self):
        self.reserve();before=private_read(self.source);self.restore(self.save())
        self.assertEqual(before,private_read(self.source));self.assertEqual(status(self.source)["reserved"],1)
    def test_tampered_backup(self):
        m=self.save();raw=self.saved.read_bytes();self.saved.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        self.refuses("backup_integrity_failure",lambda:self.restore(m));self.assertFalse(self.restored.exists())
    def test_manifest_mismatch(self):
        m=self.save();m["checkpoint"]=t("false")
        self.refuses("manifest_state_mismatch",lambda:self.restore(m));self.assertFalse(self.restored.exists())
    def test_missing_manifest_field(self):
        m=self.save();del m["bytes"];self.refuses("invalid_expected_manifest",lambda:self.restore(m))
    def test_manifest_boolean_refused(self):
        m=self.save();m["unresolved"]=False;self.refuses("invalid_expected_manifest",lambda:self.restore(m))
    def test_active_database_substitution_rejected(self):
        raw=self.source.read_bytes();self.saved.write_bytes(raw);self.saved.chmod(0o600)
        m={"schema":3,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"checkpoint":checkpoint(self.source),"unresolved":0}
        self.refuses("admission_mode_unverified",lambda:self.restore(m))
    def test_restore_destination_exists(self):
        m=self.save();self.restored.write_bytes(b"sentinel");self.restored.chmod(0o600)
        self.refuses("destination_exists",lambda:self.restore(m));self.assertEqual(self.restored.read_bytes(),b"sentinel")
    def test_destination_symlink_refused(self):
        m=self.save();self.restored.symlink_to(self.source);self.refuses("destination_exists",lambda:self.restore(m))
    def test_no_overwrite_backup(self):
        m=self.save();before=self.saved.read_bytes();self.refuses("destination_exists",self.save);self.assertEqual(before,self.saved.read_bytes())
    def test_sidecar_refused(self):
        m=self.save();Path(str(self.saved)+"-journal").touch();self.refuses("unverified_sidecar",lambda:self.restore(m))
    def test_source_sidecar_refused(self):
        Path(str(self.source)+"-journal").touch();self.refuses("unverified_sidecar",self.save)
    def test_backup_symlink_refused(self):
        m=self.save();moved=self.root/"moved";self.saved.rename(moved);self.saved.symlink_to(moved)
        with self.assertRaises(OSError):self.restore(m)
    def test_wrong_file_mode(self):
        m=self.save();self.saved.chmod(0o644);self.refuses("unsafe_snapshot",lambda:self.restore(m))
    def test_unknown_schema_refused(self):
        with contextlib.closing(sqlite3.connect(self.source,isolation_level=None)) as db:db.execute("PRAGMA user_version=2")
        self.refuses("unsupported_schema",self.save)
    def test_unexpected_trigger_refused(self):
        with contextlib.closing(sqlite3.connect(self.source,isolation_level=None)) as db:db.execute("CREATE TRIGGER extra AFTER INSERT ON operations BEGIN SELECT 1; END")
        self.refuses("unexpected_schema",self.save)
    def test_corrupt_database_refused(self):
        self.source.write_bytes(b"not sqlite")
        with self.assertRaises(sqlite3.DatabaseError):self.save()
        self.assertFalse(self.saved.exists())
    def test_quarantine_cannot_be_backed_up_as_authority(self):
        self.save();self.refuses("admission_mode_unverified",lambda:backup(self.saved,self.restored))
    def interrupt_publication(self,after_link):
        self.reserve()
        p=mp.get_context("spawn").Process(target=interrupted_backup,args=(str(self.source),str(self.saved),after_link))
        p.start();p.join(8)
        if p.is_alive():p.terminate();p.join();self.fail("interruption fixture timed out")
        self.assertEqual(p.exitcode,17)
        leftovers=list(self.root.glob(".quarantined-*"));self.assertEqual(len(leftovers),1)
        with contextlib.closing(sqlite3.connect(leftovers[0].as_uri()+"?mode=ro",uri=True)) as db:
            self.assertEqual(db.execute("SELECT mode FROM admission").fetchone()[0],"quarantine")
        self.assertEqual(status(self.source)["reserved"],1)
        return leftovers[0]
    def test_interrupted_before_publication_never_active(self):
        tmp=self.interrupt_publication(False)
        self.assertFalse(self.saved.exists())
        self.refuses("store_quarantined",lambda:self.reserve(tmp))
    def test_interrupted_after_link_never_active(self):
        tmp=self.interrupt_publication(True)
        self.assertTrue(self.saved.exists());self.assertEqual(tmp.stat().st_ino,self.saved.stat().st_ino)
        self.refuses("unsafe_fixture_database",lambda:self.reserve(self.saved))
    def test_missing_admission_row_fails_closed(self):
        with contextlib.closing(sqlite3.connect(self.source,isolation_level=None)) as db:db.execute("DELETE FROM admission")
        self.refuses("store_quarantined",self.reserve)
        self.refuses("admission_mode_unverified",self.save)
    def test_receipt_tamper_refused(self):
        self.reserve()
        recover(self.source,OP,t("reviewer"),E,lambda _:True,lambda q:{**q,"outcome":"no_write","basis":"reservation_never_dispatched","writer_excluded":True,"owner_terminal":True})
        with contextlib.closing(sqlite3.connect(self.source,isolation_level=None)) as db:db.execute("UPDATE recoveries SET evidence=?",(t("different"),))
        self.refuses("receipt_outcome_mismatch",self.save)
    def test_private_output_and_digest(self):
        m=self.save();self.restore(m)
        self.assertEqual(self.saved.stat().st_mode&0o777,0o600);self.assertEqual(self.restored.stat().st_mode&0o777,0o600)
        self.assertEqual(hashlib.sha256(self.restored.read_bytes()).hexdigest(),m["sha256"])
if __name__=="__main__":unittest.main()
