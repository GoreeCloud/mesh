import importlib.machinery
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
loader=importlib.machinery.SourceFileLoader("preview",str(Path(__file__).with_name("gc-pages-preview")))
spec=importlib.util.spec_from_loader(loader.name,loader);m=importlib.util.module_from_spec(spec);loader.exec_module(m)
def project():
    return {"name":m.PROJECT,"production_branch":"main","canonical_deployment":{"environment":"production","branch":"main","stage":{"name":"deploy","status":"success"},"id":"12345678-1234-1234-1234-123456789012","commit":"a"*40}}
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/"src";self.src.mkdir(mode=0o700);(self.src/"assets").mkdir(mode=0o700)
        self.plans=self.root/"plans"
        self.data={"index.html":b"fictional html","assets/logo.svg":b"fictional svg"}
        for n,b in self.data.items():m.write_new(self.src/n,b)
        self.patcher=patch.object(m,"PINS",[(n,m.blob(b),len(b)) for n,b in self.data.items()]);self.patcher.start();self.addCleanup(self.patcher.stop)
    def make(self):return m.plan(self.src,self.plans,project,100)["plan_sha256"]
    def test_plan_verify(self):
        h=self.make();r=m.verify(self.plans,h,project,101);self.assertTrue(r["verified"]);self.assertFalse(r["upload_authorized"])
        self.assertEqual((self.plans/h/"public"/"index.html").read_bytes(),self.data["index.html"])
        with self.assertRaises(FileExistsError):self.make()
    def test_extra_file(self):
        m.write_new(self.src/".env",b"fictional secret")
        with self.assertRaises(m.Refused):self.make()
    def test_extra_asset(self):
        m.write_new(self.src/"assets"/"extra.js",b"extra")
        with self.assertRaises(m.Refused):self.make()
    def test_missing_file(self):
        (self.src/"index.html").unlink()
        with self.assertRaises(m.Refused):self.make()
    def test_symlink(self):
        (self.src/"index.html").unlink();(self.src/"index.html").symlink_to(self.src/"assets/logo.svg")
        with self.assertRaises(OSError):self.make()
    def test_hardlink(self):
        import os
        (self.src/"index.html").unlink();os.link(self.src/"assets/logo.svg",self.src/"index.html")
        with self.assertRaises(m.Refused):self.make()
    def test_changed_source(self):
        (self.src/"index.html").write_bytes(b"wrong")
        with self.assertRaises(m.Refused):self.make()
    def test_changed_plan_asset(self):
        h=self.make();(self.plans/h/"public"/"index.html").write_bytes(b"wrong")
        with self.assertRaises(m.Refused):m.verify(self.plans,h,project,101)
    def test_changed_plan(self):
        h=self.make();(self.plans/h/"plan.json").write_bytes(b"{}")
        with self.assertRaises(m.Refused):m.verify(self.plans,h,project,101)
    def test_expiry(self):
        h=self.make()
        for now in [99,1900]:
            with self.assertRaises(m.Refused):m.verify(self.plans,h,project,now)
    def test_production_drift(self):
        h=self.make()
        def changed():
            p=project();p["canonical_deployment"]["commit"]="b"*40;return p
        with self.assertRaises(m.Refused):m.verify(self.plans,h,changed,101)
    def test_unexpected_production_branch(self):
        p=project();p["production_branch"]="other"
        with self.assertRaises(m.Refused):m.project_baseline(p)
    def test_failed_production(self):
        p=project();p["canonical_deployment"]["stage"]["status"]="failure"
        with self.assertRaises(m.Refused):m.project_baseline(p)
    def test_invalid_digest(self):
        with self.assertRaises(m.Refused):m.verify(self.plans,"../file",project,101)
    def test_nonprivate_source(self):
        self.src.chmod(0o755)
        with self.assertRaises(m.Refused):self.make()
if __name__=="__main__":unittest.main()
