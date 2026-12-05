import contextlib
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
import urllib.request
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader("gc_pages", str(Path(__file__).with_name("gc-pages")))
spec = importlib.util.spec_from_loader(loader.name, loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)
A = "a"*32
T = "fictional-token-1234567890"
D = "12345678-1234-1234-1234-123456789012"
def response(result):
    return {"success": True, "result": result}
def fake(result):
    return lambda url, token: response(result)
class Tests(unittest.TestCase):
    def test_routes(self):
        root=m.BASE+A+"/pages/projects"
        self.assertEqual(m.route(A,"projects"),root+"?page=1&per_page=10")
        self.assertEqual(m.route(A,"project","demo"),root+"/demo")
        self.assertEqual(m.route(A,"deployments","demo",page=2,environment="preview"),root+"/demo/deployments?page=2&per_page=10&env=preview")
        self.assertEqual(m.route(A,"deployment","demo",D),root+"/demo/deployments/"+D)
        self.assertEqual(m.route(A,"domains","demo"),root+"/demo/domains")
    def test_refuse_routes(self):
        for a in ["../etc","b"*31,"http://other",A+"\n"]:
            with self.assertRaises(m.Refused):m.route(a,"projects")
        for n in ["../demo","demo?x","demo%2F","Demo","demo#x"]:
            with self.assertRaises(m.Refused):m.route(A,"project",n)
        for op in ["delete","deploy","api","rollback"]:
            with self.assertRaises(m.Refused):m.route(A,op)
        with self.assertRaises(m.Refused):m.route(A,"deployment","demo","../x")
    def test_pagination(self):
        for page, size in [(0,1),(1,11),(10001,1),(True,1)]:
            with self.assertRaises(m.Refused):m.route(A,"projects",page=page,per_page=size)
        with self.assertRaises(m.Refused):m.route(A,"deployments","demo",environment="other")
    def test_projection(self):
        p={"name":"demo","domains":["demo.example.test"],"production_branch":"main","deployment_configs":{"env_vars":{"SECRET":T}},"build_config":{"web_analytics_token":T},"source":{"config":{"owner":T}}}
        r=m.query(A,T,"projects",transport=fake([p]))
        self.assertEqual(r["items"][0]["name"],"demo")
        self.assertNotIn(T,str(r))
        self.assertNotIn("deployment_configs",str(r))
    def test_deployment_projection(self):
        d={"id":D,"environment":"production","latest_stage":{"name":"deploy","status":"success","private":T},"deployment_trigger":{"metadata":{"branch":"main","commit_hash":"a123456","commit_message":T}}}
        r=m.query(A,T,"deployment",project="demo",deployment=D,transport=fake(d))
        self.assertEqual(r["stage"]["status"],"success")
        self.assertNotIn(T,str(r))
    def test_target_mismatch(self):
        with self.assertRaises(m.Refused):m.query(A,T,"project",project="demo",transport=fake({"name":"other"}))
        with self.assertRaises(m.Refused):m.query(A,T,"deployment",project="demo",deployment=D,transport=fake({"id":"aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"}))
    def test_reflected_secret(self):
        with self.assertRaises(m.Refused):m.query(A,T,"project",project="demo",transport=fake({"name":"demo","production_branch":T}))
    def test_domain_projection(self):
        r=m.query(A,T,"domains",project="demo",transport=fake([{"name":"demo.example.test","status":"active","validation_data":{"txt_value":T}}]))
        self.assertEqual(r,{"items":[{"name":"demo.example.test","status":"active"}],"count":1})
    def test_malformed(self):
        for bad in (None,{},[{}], [{}]*11):
            with self.assertRaises(m.Refused):m.query(A,T,"projects",transport=fake(bad))
        with self.assertRaises(m.Refused):m.query(A,T,"projects",transport=lambda *a:{"success":False,"errors":[{"message":T}]})
        with self.assertRaises(m.Refused):m.unique([("success",False),("success",True)])
    def test_auth_check(self):
        r=m.query(A,T,"auth-check",per_page=1,transport=fake([{"private":T}]))
        self.assertEqual(r,{"authenticated_pages_read":True,"sample_count":1})
    def test_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"private"
            m.save_config(p,A,T)
            self.assertEqual(m.load_config(p),(A,T))
            self.assertEqual((p/m.FILENAME).stat().st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError):m.save_config(p,A,T)
            (p/m.FILENAME).chmod(0o644)
            with self.assertRaises(m.Refused):m.load_config(p)
    def test_symlink_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"private";p.mkdir(mode=0o700)
            target=Path(d)/"other";target.write_text("do not read")
            (p/m.FILENAME).symlink_to(target)
            with self.assertRaises(OSError):m.load_config(p)
            (p/m.FILENAME).unlink()
            (p/m.FILENAME).write_text("CLOUDFLARE_ACCOUNT_ID="+A+"\nCLOUDFLARE_ACCOUNT_ID="+A+"\n")
            (p/m.FILENAME).chmod(0o600)
            with self.assertRaises(m.Refused):m.load_config(p)
    def test_redirect_refused(self):
        with self.assertRaises(m.Refused):
            m.NoRedirect().redirect_request(urllib.request.Request("https://api.cloudflare.com"),None,302,"",{},"https://other.invalid")
    def test_cli_no_write_commands(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for a in [["delete","demo"],["projects","--token",T],["deployments","demo","--env","production"]]:
                with self.assertRaises(SystemExit):m.parser().parse_args(a)
    def test_api_transport_fixed_get(self):
        class Reply:
            status=200
            def geturl(self):return m.route(A,"projects")
            def read(self,n):
                self.assert_bound=n
                return b'{"success":true,"result":[]}'
            def __enter__(self):return self
            def __exit__(self,*args):pass
        class Opener:
            def open(self,req,timeout):
                self.req=req;self.timeout=timeout;return Reply()
        o=Opener()
        with patch.object(m.urllib.request,"build_opener",return_value=o) as f:
            self.assertEqual(m.fetch(m.route(A,"projects"),T)["result"],[])
            self.assertEqual(o.req.method,"GET")
            self.assertEqual(o.req.get_header("Authorization"),"Bearer "+T)
            self.assertEqual(o.timeout,12)
            self.assertEqual(f.call_args.args[0].proxies,{})
    def test_deployment_project_and_url(self):
        d={"id":D,"project_name":"other","url":"https://demo.pages.dev"}
        with self.assertRaises(m.Refused):m.query(A,T,"deployment",project="demo",deployment=D,transport=fake(d))
        d["project_name"]="demo"
        self.assertEqual(m.query(A,T,"deployment",project="demo",deployment=D,transport=fake(d))["url"],d["url"])
        d["url"]="https://demo.pages.dev/?secret="+T
        self.assertIsNone(m.query(A,T,"deployment",project="demo",deployment=D,transport=fake(d))["url"])
    def test_cli_errors_do_not_echo_token(self):
        out=io.StringIO()
        with contextlib.redirect_stderr(out):
            with self.assertRaises(SystemExit):m.parser().parse_args(["projects","--token",T])
        self.assertNotIn(T,out.getvalue())
    def test_noninteractive_enrollment(self):
        if not os.isatty(0):
            with contextlib.redirect_stderr(io.StringIO()):self.assertEqual(m.main(["login"]),1)
if __name__=="__main__":
    unittest.main()
