import datetime as dt, importlib.machinery, importlib.util, json, tempfile, unittest
from pathlib import Path
loader=importlib.machinery.SourceFileLoader("status",str(Path(__file__).with_name("gc-work-status")))
spec=importlib.util.spec_from_loader(loader.name,loader); w=importlib.util.module_from_spec(spec); loader.exec_module(w)
NOW=dt.datetime(2026,12,4,14,0,tzinfo=dt.timezone.utc)
def row(minutes,state="passed"):
    return {"schema":1,"timestamp":(NOW-dt.timedelta(minutes=minutes)).isoformat(timespec="seconds"),"checks":[{"check":n,"state":state if i==0 else "passed","category":"none" if state=="passed" or i else "http-503","elapsed_ms":10} for i,n in enumerate(w.NAMES)]}
def status(rows):
    return w.evaluate(rows,NOW)["checks"][0]["state"]
class Tests(unittest.TestCase):
    def test_healthy(self): self.assertEqual(status([row(0)]),"healthy")
    def test_transient(self):
        self.assertEqual(status([row(15),row(1,"failed"),row(0,"failed")]),"transient_failure")
    def test_confirmed(self):
        self.assertEqual(status([row(30),row(15,"failed"),row(0,"failed")]),"confirmed_failure")
    def test_recovery(self):
        self.assertEqual(status([row(30,"failed"),row(15,"failed"),row(0)]),"healthy")
    def test_gap_and_staleness(self):
        self.assertEqual(status([row(60,"failed"),row(0,"failed")]),"transient_failure")
        self.assertEqual(status([row(36)]),"stale")
    def test_bad_chronology(self):
        for rows in ([row(0),row(1)],[row(-1)]):
            with self.assertRaises(ValueError): status(rows)
    def test_private_history(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"history.json"; p.write_text(json.dumps([row(0)])); p.chmod(0o600)
            self.assertEqual(len(w.read_history(Path(d),lambda x:True)),1)
            p.chmod(0o644)
            with self.assertRaises(ValueError): w.read_history(Path(d),lambda x:True)
            p.unlink(); p.symlink_to("/dev/null")
            with self.assertRaises(OSError): w.read_history(Path(d),lambda x:True)
    def test_doctor_pin_rejects_unreviewed_source(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"doctor"; p.write_text("raise AssertionError('must not execute')"); p.chmod(0o700)
            with self.assertRaises(ValueError): w.schema_validator(p)
if __name__=="__main__": unittest.main()
