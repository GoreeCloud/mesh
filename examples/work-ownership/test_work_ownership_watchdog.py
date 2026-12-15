# SPDX-License-Identifier: Apache-2.0
import unittest,tempfile,os
from pathlib import Path
from work_ownership_watchdog import route,load,baseline,valid,classify,locked
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.msg=[]
    def tearDown(self): self.tmp.cleanup()
    def send(self,msg): self.msg.append(msg); return "delivered"
    def run_check(self,state,t=1000,send=None): return route(self.root,state,t,send or self.send)
    def test_baseline_no_alert(self):
        self.assertEqual(self.run_check("healthy"),"unchanged"); self.assertEqual(self.msg,[])
    def test_two_failures(self):
        self.assertEqual(self.run_check("attention"),"transient")
        self.assertEqual(self.run_check("attention",1900),"delivered")
        self.assertEqual(self.run_check("attention",2800),"unchanged");self.assertEqual(len(self.msg),1)
    def test_recovery(self):
        self.run_check("attention");self.run_check("attention",1900)
        self.assertEqual(self.run_check("healthy",2800),"delivered")
        self.assertIn("not a data-uniqueness assertion",self.msg[-1])
    def test_running_no_mutation(self):
        self.run_check("attention"); old=load(self.root)
        self.assertEqual(self.run_check("running",1900),"running");self.assertEqual(old,load(self.root))
    def test_running_not_recovery(self):
        self.run_check("attention");self.run_check("attention",1900)
        self.run_check("running",2800);self.assertEqual(load(self.root)["state"],"attention")
    def test_long_gap_breaks_streak(self):
        self.run_check("attention");self.assertEqual(self.run_check("attention",5000),"transient"); self.assertEqual(self.msg,[])
    def test_rapid_repeat_not_confirmation(self):
        self.run_check("attention"); self.assertEqual(self.run_check("attention",1001),"transient")
        self.assertEqual(load(self.root)["streak"],1); self.assertEqual(self.msg,[])
        self.assertEqual(self.run_check("attention",1900),"delivered")
    def test_clean_breaks_streak(self):
        self.run_check("attention");self.run_check("healthy",1900)
        self.assertEqual(self.run_check("attention",2800),"transient")
    def test_uncertain_not_replayed(self):
        self.run_check("attention");self.assertEqual(self.run_check("attention",1900,lambda x:"uncertain"),"uncertain")
        self.assertEqual(self.run_check("attention",2800),"uncertain");self.assertEqual(self.msg,[])
    def test_rejected_retry(self):
        self.run_check("attention");self.assertEqual(self.run_check("attention",1900,lambda x:"rejected"),"rejected")
        self.assertEqual(self.run_check("attention",2800),"delivered")
    def test_interrupted_delivery(self):
        def crash(x): raise KeyboardInterrupt()
        self.run_check("attention")
        with self.assertRaises(KeyboardInterrupt):self.run_check("attention",1900,crash)
        self.assertEqual(self.run_check("attention",2800),"uncertain")
    def test_no_content_in_state(self):
        self.run_check("attention");self.assertEqual(set(load(self.root)),set(baseline()))
        self.assertEqual((self.root/"watchdog.json").stat().st_mode&0o777,0o600)
    def test_bad_state(self):
        p=self.root/"watchdog.json";p.write_text("{}");p.chmod(0o600)
        with self.assertRaises(ValueError):self.run_check("healthy")
    def test_symlink_refused(self):
        (self.root/"watchdog.json").symlink_to(self.root/"other")
        with self.assertRaises(OSError):self.run_check("healthy")
    def test_clock_reversal(self):
        self.run_check("healthy")
        with self.assertRaises(ValueError):self.run_check("healthy",999)
    def test_lock_contention(self):
        fd=locked(self.root)
        try:
            with self.assertRaises(BlockingIOError):locked(self.root)
        finally:os.close(fd)
    def test_valid_health(self):
        r={"status":"healthy","reason":"scheduled_observer_fresh","scope":"observer_liveness_only"}
        self.assertEqual(classify(r,0),"healthy");self.assertEqual(classify(r,1),"attention")
        self.assertEqual(classify({**r,"extra":"private"},0),"attention")
    def test_valid_running(self):
        r={"status":"running","reason":"execution_in_progress","scope":"observer_liveness_only"}
        self.assertEqual(classify(r,1),"running");self.assertEqual(classify(r,0),"attention")
    def test_invalid_health(self):
        self.assertEqual(classify(None,0),"attention")
        self.assertEqual(classify({"status":"healthy","reason":"other","scope":"observer_liveness_only"},0),"attention")
if __name__=="__main__": unittest.main()
