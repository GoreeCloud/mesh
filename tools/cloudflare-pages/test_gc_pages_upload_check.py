import contextlib
import copy
import importlib.machinery
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch
loader=importlib.machinery.SourceFileLoader("upload_check",str(Path(__file__).with_name("gc-pages-upload-check")))
spec=importlib.util.spec_from_loader(loader.name,loader);m=importlib.util.module_from_spec(spec);loader.exec_module(m)
D="12345678-1234-1234-1234-123456789012"
B="22345678-1234-1234-1234-123456789012"
H="a"*64
def plan():
 return {"operation":"preview-plan-only","project":m.PROJECT,"branch":m.BRANCH,"commit":m.COMMIT,"upload_authorized":False,"baseline":{"production_branch":"main","id":B,"commit":"b"*40},"created":100,"expires":1900}
def project():
 return {"name":m.PROJECT,"production_branch":"main","canonical_deployment":{"id":B,"environment":"production","branch":"main","commit":"b"*40,"stage":{"name":"deploy","status":"success"}}}
def deployment():
 return {"id":D,"environment":"preview","branch":m.BRANCH,"commit":m.COMMIT,"stage":{"name":"deploy","status":"success"},"url":"https://fixture.goreecloud-website.pages.dev","created_on":"1970-01-01T00:02:00Z"}
class Tests(unittest.TestCase):
 def test_rehearse(self):
  r=m.rehearsal(H,lambda _:plan(),lambda:{"version":m.WRANGLER})
  self.assertFalse(r["upload_authorized"]);self.assertFalse(r["remote_write_performed"]);self.assertEqual(r["arguments"][0:3],["pages","deploy","/reviewed-public"]);self.assertIn(m.BRANCH,r["arguments"])
 def test_exact_plan(self):
  for k,v in [("operation","apply"),("project","other"),("branch","main"),("commit","a"*40),("upload_authorized",True),("expires",99999)]:
   p=plan();p[k]=v
   with self.assertRaises(m.Refused):m.fixed_command(p)
 def test_drift_during_check(self):
  p=plan();q=copy.deepcopy(p);q["baseline"]["commit"]="c"*40
  with self.assertRaises(m.Refused):m.rehearsal(H,unittest.mock.Mock(side_effect=[p,q]),lambda:{})
 def test_result(self):
  self.assertTrue(m.result_matches(plan(),deployment(),D,project())["verified_preview"])
 def test_bad_result(self):
  for k,v in [("id",B),("environment","production"),("branch","main"),("commit","a"*40),("stage",{"name":"deploy","status":"failure"}),("url","https://elsewhere.invalid"),("created_on","1970-01-01T00:00:00Z")]:
   d=deployment();d[k]=v
   with self.assertRaises(m.Refused):m.result_matches(plan(),d,D,project())
 def test_baseline_drift(self):
  p=project();p["canonical_deployment"]["commit"]="c"*40
  with self.assertRaises(m.Refused):m.result_matches(plan(),deployment(),D,p)
 def test_bad_baseline(self):
  p=project();p["production_branch"]="other"
  with self.assertRaises(m.Refused):m.result_matches(plan(),deployment(),D,p)
 def test_original_id_refused(self):
  with self.assertRaises(m.Refused):m.result_matches(plan(),deployment(),B,project())
 def test_postcheck_fixed_reads(self):
  calls=[]
  def q(args):
   calls.append(args)
   return deployment() if args[0]=="deployment" else project()
  self.assertTrue(m.postcheck(H,D,lambda _:plan(),q)["verified_preview"])
  self.assertEqual(calls,[["deployment",m.PROJECT,D],["project",m.PROJECT]])
 def test_runtime_locator_rejects_untrusted(self):
  import tempfile
  with tempfile.TemporaryDirectory() as d:
   h=Path(d);p=h/".config/goreecloud/pages-wrangler-runtime.json";p.parent.mkdir(parents=True)
   p.write_text('{"root":"/tmp/elsewhere","node":"/usr/bin/node"}');p.chmod(0o600)
   with patch.object(m.Path,"home",return_value=h):
    with self.assertRaises(m.Refused):m.runtime_locations()
 def test_no_apply(self):
  with contextlib.redirect_stderr(io.StringIO()):
   with self.assertRaises(SystemExit):m.main(["apply",H])
 def test_help_no_network(self):
  with patch.object(m,"offline_help",side_effect=AssertionError("must not run")),contextlib.redirect_stdout(io.StringIO()):
   with self.assertRaises(SystemExit):m.main(["--help"])
if __name__=="__main__":unittest.main()
