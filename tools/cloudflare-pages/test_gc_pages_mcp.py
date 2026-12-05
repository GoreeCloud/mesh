import importlib.machinery,importlib.util,json,unittest
from pathlib import Path
p=Path(__file__).with_name("gc-pages-mcp")
l=importlib.machinery.SourceFileLoader("pages_mcp",str(p));s=importlib.util.spec_from_loader(l.name,l);m=importlib.util.module_from_spec(s);l.exec_module(m)
def req(method="tools/call",name="pages_account_status",args=None,version=m.PROTOCOL):
 p={"_meta":{m.PV:version,m.CV:{}}}
 if method=="tools/call":p.update(name=name,arguments={} if args is None else args)
 return {"jsonrpc":"2.0","id":1,"method":method,"params":p}
def sample():
 return {"environment":"production","created_on":"2026-11-15T00:37:54.422Z","stage":{"name":"deploy","status":"success"},"id":"private","commit":"private","url":"private","branch":"private"}
class Tests(unittest.TestCase):
 def test_discover_list(self):
  r=m.Reader(permit=lambda:True)
  self.assertEqual(r.handle(req("server/discover"))["result"]["supportedVersions"],[m.PROTOCOL])
  tools=r.handle(req("tools/list"))["result"]["tools"];self.assertEqual(len(tools),5)
  self.assertTrue(all(t["annotations"]["readOnlyHint"] and not t["inputSchema"]["additionalProperties"] for t in tools))
 def test_default_deny(self):
  r=m.Reader(read=lambda _:self.fail("read called"))
  for op in ("server/discover","tools/list","tools/call"):self.assertIn("error",r.handle(req(op)))
 def test_fixed_operations(self):
  self.assertEqual(len(m.TOOLS),5)
  r=m.Reader(read=lambda n:{"authenticated_pages_read":True,"sample_count":1},permit=lambda:True)
  out=r.handle(req())["result"];self.assertFalse(out["isError"])
  self.assertEqual(json.loads(out["content"][0]["text"]),{"authenticated_pages_read":True,"has_projects":True})
 def test_invalid_requests(self):
  r=m.Reader(read=lambda _:self.fail("read called"),permit=lambda:True)
  for q in [req(name="deploy"),req(args={"project":"other"}),req(args=[]),req(version="2025-11-25"),req("exec"),req("resources/read")]:self.assertIn("error",r.handle(q))
  q=req();q["params"]["_meta"]["actor"]="owner";self.assertIn("error",r.handle(q))
 def test_revoke_before_release(self):
  permitted=[True]
  def read(n):permitted[0]=False;return {"authenticated_pages_read":True,"sample_count":1}
  r=m.Reader(read=read,permit=lambda:permitted[0]);self.assertTrue(r.handle(req())["result"]["isError"])
  self.assertIn("error",r.handle(req()))
 def test_projection(self):
  p={"name":m.PROJECT,"production_branch":"main","canonical_deployment":sample(),"latest_deployment":sample(),"domains":["private.invalid"],"secret":"private"}
  out=m.project(p);self.assertNotIn("private",json.dumps(out));self.assertEqual(out["domain_count"],1)
  d={"items":[sample()],"count":1,"page":1,"per_page":5,"total_count":59}
  self.assertEqual(m.projection("pages_production_history",d)["total_count"],59)
  with self.assertRaises(m.Denied):m.projection("pages_preview_history",d)
  self.assertEqual(m.projection("pages_domain_status",{"items":[{"name":"private.invalid","status":"active"}],"count":1})["status_counts"],{"active":1})
 def test_bad_source(self):
  for val in [None,{"authenticated_pages_read":1,"sample_count":1},{"authenticated_pages_read":True,"sample_count":2},{"authenticated_pages_read":True,"sample_count":1,"secret":"private"}]:
   r=m.Reader(read=lambda _:val,permit=lambda:True);out=r.handle(req())["result"];self.assertTrue(out["isError"]);self.assertNotIn("private",json.dumps(out))
 def test_duplicate_json(self):
  with self.assertRaises(m.Denied):m.decode(b'{"id":1,"id":2}')
 def test_rate_bound(self):
  t=[100];r=m.Reader(read=lambda _:{"authenticated_pages_read":True,"sample_count":1},permit=lambda:True,clock=lambda:t[0])
  for i in range(12):self.assertFalse(r.handle(req())["result"]["isError"])
  self.assertIn("error",r.handle(req()));t[0]+=60;self.assertFalse(r.handle(req())["result"]["isError"])
if __name__=="__main__":unittest.main()
