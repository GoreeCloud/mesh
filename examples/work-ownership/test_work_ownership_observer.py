# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
from pathlib import Path
import unittest
from work_ownership_observer import (
    baseline, validate_audit, transition, route, load, save, locked,
    COUNTERS,SIZES,TEST_MESSAGE,pending_status,health_result,
)
class Observer(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.msg=[]
    def tearDown(self): self.tmp.cleanup()
    def deliver(self,msg): self.msg.append(msg); return "delivered"
    def run_route(self,overlap=False,pending=False,t=1000,send=None):
        return route(self.root,overlap,pending,t,send or self.deliver)
    def test_clean_baseline(self):
        self.assertEqual(self.run_route(),"unchanged")
        self.assertEqual(self.msg,[])
        self.assertEqual(load(self.root)["checked_at"],1000)
    def test_exact_overlap_alert_then_quiet(self):
        self.assertEqual(self.run_route(True),"delivered")
        self.assertEqual(self.run_route(True,t=2800),"unchanged")
        self.assertEqual(len(self.msg),1)
        self.assertIn("exact overlap",self.msg[0])
    def test_recovery(self):
        self.run_route(True)
        self.assertEqual(self.run_route(False,t=2800),"delivered")
        self.assertIn("recovery",self.msg[-1])
    def test_pending_without_identifier(self):
        self.run_route(pending=True)
        self.assertIn("owner review",self.msg[0])
        self.assertNotIn("task_id",self.msg[0])
    def test_two_failed_observations(self):
        self.assertEqual(self.run_route(None),"transient")
        self.assertEqual(self.run_route(None,t=2800),"delivered")
        self.assertIn("verification failure",self.msg[-1])
    def test_long_gap_breaks_streak(self):
        self.run_route(None)
        self.assertEqual(self.run_route(None,t=10000),"transient")
        self.assertEqual(self.msg,[])
    def test_unavailable_not_false_recovery(self):
        self.run_route(True)
        self.run_route(None,t=2800)
        self.assertEqual(load(self.root)["latched"],["overlap"])
    def test_partial_observation_not_false_recovery(self):
        self.run_route(pending=True)
        self.assertEqual(self.run_route(None,False,t=2800),"transient")
        self.assertEqual(load(self.root)["latched"],["pending"])
        self.assertEqual(len(self.msg),1)
    def test_invalid_boolean(self):
        with self.assertRaises(ValueError): transition(baseline(),1,False,1000)
    def test_pending_during_active_registration_is_unverified(self):
        import os,fcntl
        root=self.root/".config/goreecloud/vikunja-cli"
        root.mkdir(parents=True,mode=0o700)
        lock=root/"task-registration.lock"; lock.touch(mode=0o600)
        marker=root/"task-registration.pending.json"; marker.write_text("fictional private receipt"); marker.chmod(0o600)
        self.assertTrue(pending_status(self.root))
        fd=os.open(lock,os.O_RDWR)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertIsNone(pending_status(self.root))
        finally: os.close(fd)
        marker.unlink()
        self.assertFalse(pending_status(self.root))
    def test_clean_observation_clears_failure(self):
        self.run_route(None)
        self.run_route(None,t=2800)
        self.run_route(False,t=4600)
        self.assertEqual(load(self.root)["latched"],[])
    def test_uncertain_delivery_not_repeated(self):
        self.assertEqual(self.run_route(True,send=lambda msg:"uncertain"),"uncertain")
        self.assertEqual(self.run_route(True,t=2800),"uncertain")
        self.assertEqual(self.msg,[])
    def test_rejected_delivery_can_retry(self):
        self.assertEqual(self.run_route(True,send=lambda msg:"rejected"),"rejected")
        self.assertEqual(self.run_route(True,t=2800),"delivered")
        self.assertEqual(len(self.msg),1)
    def test_crash_after_latch(self):
        def crash(msg): raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt): self.run_route(True,send=crash)
        self.assertEqual(load(self.root)["delivery"],"uncertain")
        self.assertEqual(self.run_route(True,t=2800),"uncertain")
    def test_bad_state_refused(self):
        p=self.root/"transition.json"; p.write_text('{"schema":1}'); p.chmod(0o600)
        with self.assertRaises(ValueError): self.run_route()
    def test_state_symlink_refused(self):
        (self.root/"transition.json").symlink_to(self.root/"target")
        with self.assertRaises(OSError): self.run_route()
    def test_concurrent_lock_refused(self):
        fd=locked(self.root)
        try:
            with self.assertRaises(BlockingIOError): locked(self.root)
        finally:
            import os
            os.close(fd)
    def test_clock_reversal(self):
        self.run_route(t=1000)
        with self.assertRaises(ValueError): self.run_route(t=999)
    def test_audit_shape_and_privacy(self):
        row={"status":"observed","scope":"visible_authorized_records","atomic":False,**{k:0 for k in COUNTERS},**{k:1 for k in SIZES}}
        self.assertFalse(validate_audit(row))
        self.assertTrue(validate_audit({**row,"long_paragraph_pairs":1}))
        for bad in ({**row,"private":"secret"},{**row,"atomic":True},{**row,"plane_projects":0},{**row,"vikunja_tasks":True}):
            with self.assertRaises(ValueError): validate_audit(bad)
    def test_native_conflict_triggers_alert(self):
        row={"status":"observed","scope":"visible_authorized_records","atomic":False,**{k:0 for k in COUNTERS},**{k:1 for k in SIZES}}
        row["cross_service_reference_conflicts"]=1
        self.assertTrue(validate_audit(row))
        self.assertEqual(self.run_route(validate_audit(row)),"delivered")
        self.assertIn("reference conflict",self.msg[0])
    def test_old_schema_refused(self):
        row={"status":"observed","scope":"visible_authorized_records","atomic":False,**{k:0 for k in COUNTERS},**{k:1 for k in SIZES}}
        del row["cross_service_reference_conflicts"]
        with self.assertRaises(ValueError): validate_audit(row)
    def test_no_private_record_in_state(self):
        self.run_route(True,True)
        state=load(self.root)
        self.assertEqual(set(state),{"schema","latched","delivery","failures","checked_at"})
        self.assertEqual((self.root/"transition.json").stat().st_mode&0o777,0o600)
    def health_fixture(self):
        import datetime as dt
        def stamp(t): return dt.datetime.fromtimestamp(t,dt.timezone.utc).strftime("%a %Y-%m-%d %H:%M:%S UTC")
        now=1796498400
        state={**baseline(),"checked_at":now-100}
        timer={"ActiveState":"active","UnitFileState":"enabled","LastTriggerUSec":stamp(now-105),"NextElapseUSecRealtime":stamp(now+1695)}
        service={"ActiveState":"inactive","Result":"success","ExecMainStatus":"0","ExecMainStartTimestamp":stamp(now-105),"ExecMainExitTimestamp":stamp(now-100)}
        return state,timer,service,now,stamp
    def test_health_fresh(self):
        a,b,c,t,_=self.health_fixture()
        self.assertEqual(health_result(a,b,c,t)["status"],"healthy")
    def test_health_disabled(self):
        a,b,c,t,_=self.health_fixture()
        self.assertEqual(health_result(a,{**b,"UnitFileState":"disabled"},c,t)["reason"],"timer_not_active_enabled")
    def test_health_stale_timer(self):
        a,b,c,t,stamp=self.health_fixture()
        self.assertEqual(health_result(a,{**b,"LastTriggerUSec":stamp(t-3600)},c,t)["reason"],"timer_stale")
    def test_health_missing_receipt(self):
        a,b,c,t,_=self.health_fixture()
        self.assertEqual(health_result(baseline(),b,c,t)["reason"],"observer_receipt_stale")
    def test_health_service_failure(self):
        a,b,c,t,_=self.health_fixture()
        self.assertEqual(health_result(a,b,{**c,"Result":"exit-code","ExecMainStatus":"1"},t)["reason"],"service_failed")
    def test_health_in_progress(self):
        a,b,c,t,stamp=self.health_fixture()
        self.assertEqual(health_result(a,b,{**c,"ActiveState":"activating","ExecMainStartTimestamp":stamp(t-2)},t)["status"],"running")
        self.assertEqual(health_result(a,b,{**c,"ActiveState":"activating","ExecMainStartTimestamp":stamp(t-200)},t)["reason"],"execution_overdue")
    def test_health_uncertain(self):
        a,b,c,t,_=self.health_fixture()
        self.assertEqual(health_result({**a,"delivery":"uncertain"},b,c,t)["reason"],"delivery_uncertain")
        self.assertEqual(health_result({**a,"failures":1},b,c,t)["reason"],"audit_unverified")
    def test_health_no_false_claim_about_duplicates(self):
        a,b,c,t,_=self.health_fixture()
        result=health_result({**a,"latched":["overlap"],"delivery":"delivered"},b,c,t)
        self.assertEqual(result["status"],"healthy")
        self.assertEqual(result["scope"],"observer_liveness_only")
    def test_health_future_receipt(self):
        a,b,c,t,_=self.health_fixture()
        self.assertEqual(health_result({**a,"checked_at":t+1},b,c,t)["reason"],"observer_receipt_stale")
    def test_test_message(self):
        self.assertIn("test only",TEST_MESSAGE)
        self.assertIn("No duplication or outage",TEST_MESSAGE)
if __name__=="__main__":
    unittest.main()
