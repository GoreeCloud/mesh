import hashlib, importlib.machinery, importlib.util, os, tempfile, unittest
from pathlib import Path
loader=importlib.machinery.SourceFileLoader("launcher",str(Path(__file__).with_name("gc-work-mcp")))
spec=importlib.util.spec_from_loader(loader.name,loader); w=importlib.util.module_from_spec(spec); loader.exec_module(w)
class Test(unittest.TestCase):
    def test_exact_source_pin(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/"fixture.mjs"; p.write_bytes(b"fixture"); p.chmod(0o600)
            pins={p.name:hashlib.sha256(b"fixture").hexdigest()}
            w.verify(root,pins)
            p.write_bytes(b"modified")
            with self.assertRaises(ValueError): w.verify(root,pins)
    def test_modes_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/"fixture.mjs"; p.write_bytes(b"fixture"); p.chmod(0o644)
            pins={p.name:hashlib.sha256(b"fixture").hexdigest()}
            with self.assertRaises(ValueError): w.verify(root,pins)
            p.unlink(); p.symlink_to("/dev/null")
            with self.assertRaises(OSError): w.verify(root,pins)
    def test_fixed_scope(self):
        self.assertEqual(w.SCOPES.split(","),["plane.projects-page-summary","vikunja.projects-summary","vikunja.projects-v2-summary"])
if __name__=="__main__": unittest.main()
