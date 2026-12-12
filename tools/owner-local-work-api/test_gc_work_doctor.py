import importlib.machinery,importlib.util,unittest,tempfile,subprocess,json,os
from pathlib import Path
loader=importlib.machinery.SourceFileLoader("doctor",str(Path(__file__).with_name("gc-work-doctor")))
spec=importlib.util.spec_from_loader(loader.name,loader); d=importlib.util.module_from_spec(spec); loader.exec_module(d)
class Test(unittest.TestCase):
    def receipt(self):
        return {"schema":1,"timestamp":"2026-12-04T14:00:00+00:00","checks":[{"check":n,"state":"passed","category":"none","elapsed_ms":0} for n,_ in d.CHECKS]}
    def test_exact_scope(self):
        self.assertEqual(tuple(name for name,_ in d.CHECKS),("plane-v1",))
        r=self.receipt(); r["checks"].append({"check":"retired","state":"passed","category":"none","elapsed_ms":0})
        self.assertFalse(d.valid_receipt(r))
    def test_classification_and_redaction(self):
        x=d.check("plane-v1",["fake"],lambda *a,**k:subprocess.CompletedProcess(a,1,"private value","gc-work: plane GET: permission HTTP 403; no further retry\nsecret"))
        self.assertEqual(x["category"],"http-403"); self.assertNotIn("secret",json.dumps(x)); self.assertNotIn("private value",json.dumps(x))
    def test_timeout(self):
        def timeout(*a,**k): raise subprocess.TimeoutExpired(a,25)
        self.assertEqual(d.check("plane-v1",["fake"],timeout)["category"],"timeout")
    def test_bounded_private_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"state"
            for _ in range(25): d.append_receipt(root,self.receipt())
            p=root/"history.json"; self.assertEqual(len(json.loads(p.read_text())),20); self.assertEqual(p.stat().st_mode&0o777,0o600)
    def test_symlink_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"state"; root.mkdir(mode=0o700); other=Path(tmp)/"other"; other.write_text("untouched"); (root/"history.json").symlink_to(other)
            with self.assertRaises(OSError): d.append_receipt(root,self.receipt())
            self.assertEqual(other.read_text(),"untouched")
    def test_malformed_history_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"state"; root.mkdir(mode=0o700); p=root/"history.json"; p.write_text('[{"secret":"private"}]'); p.chmod(0o600)
            with self.assertRaises(ValueError): d.append_receipt(root,self.receipt())
            self.assertIn("private",p.read_text())
    def test_schema_rejects_extra_fields(self):
        r=self.receipt(); r["checks"][0]["body"]="private"; self.assertFalse(d.valid_receipt(r))
if __name__=="__main__": unittest.main()

