import importlib.machinery,importlib.util,tempfile,unittest
from pathlib import Path
loader=importlib.machinery.SourceFileLoader("notify",str(Path(__file__).with_name("gc-work-notify")))
spec=importlib.util.spec_from_loader(loader.name,loader); n=importlib.util.module_from_spec(spec); loader.exec_module(n)
H=["healthy"]
F=["confirmed_failure"]
T=["transient_failure"]
S=["stale"]
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name); self.messages=[]
    def send(self,m): self.messages.append(m); return "delivered"
    def test_exact_scope(self):
        self.assertEqual(n.NAMES,("plane-v1",))
        self.assertEqual(n.LABELS,("Plane v1",))
        self.assertFalse(n.valid_state({"schema":1,"latched":["clear"]*3,"delivery":"baseline"}))
    def test_baseline_and_transient(self):
        self.assertEqual(n.route(self.root,H,self.send),"unchanged")
        self.assertEqual(n.route(self.root,T,self.send),"unchanged")
        self.assertEqual(self.messages,[])
    def test_failure_dedup_and_recovery(self):
        self.assertEqual(n.route(self.root,F,self.send),"delivered")
        self.assertEqual(n.route(self.root,F,self.send),"unchanged")
        self.assertEqual(n.route(self.root,T,self.send),"unchanged")
        self.assertEqual(n.route(self.root,H,self.send),"delivered")
        self.assertEqual(n.route(self.root,H,self.send),"unchanged")
        self.assertEqual(len(self.messages),2); self.assertIn("recovery",self.messages[1])
    def test_stale(self):
        self.assertEqual(n.route(self.root,S,self.send),"delivered")
        self.assertIn("unverified",self.messages[0]); self.assertNotIn("failure",self.messages[0])
    def test_definite_rejection_can_retry(self):
        self.assertEqual(n.route(self.root,F,lambda m:"rejected"),"rejected")
        self.assertEqual(n.route(self.root,F,self.send),"delivered")
        self.assertEqual(len(self.messages),1)
    def test_ambiguity_does_not_resend(self):
        self.assertEqual(n.route(self.root,F,lambda m:"uncertain"),"uncertain")
        self.assertEqual(n.route(self.root,F,self.send),"uncertain")
        self.assertEqual(self.messages,[])
        self.assertEqual(n.route(self.root,H,self.send),"delivered")
    def test_crash_latches_before_network(self):
        def crash(m): raise RuntimeError("simulated crash")
        with self.assertRaises(RuntimeError): n.route(self.root,F,crash)
        self.assertEqual(n.route(self.root,F,self.send),"uncertain")
        self.assertEqual(self.messages,[])
    def test_symlink_state_refused(self):
        (self.root/"transition.json").symlink_to("/dev/null")
        with self.assertRaises(OSError): n.route(self.root,F,self.send)
    def test_invalid_status_rejected(self):
        for x in ({},{"schema":1,"age_seconds":0,"checks":[]},{"schema":1,"age_seconds":0,"checks":[{"check":k,"state":"healthy","private":"secret"} for k in n.NAMES]}):
            with self.assertRaises(ValueError): n.validate_status(x)
    def test_private_state(self):
        import stat
        n.route(self.root,F,self.send)
        self.assertEqual(stat.S_IMODE((self.root/"transition.json").stat().st_mode),0o600)
        self.assertNotIn("Work API", (self.root/"transition.json").read_text())
if __name__=="__main__": unittest.main()
