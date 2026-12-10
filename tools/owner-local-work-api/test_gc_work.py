import contextlib
import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
loader=importlib.machinery.SourceFileLoader("work",str(Path(__file__).with_name("gc-work")))
spec=importlib.util.spec_from_loader(loader.name,loader)
w=importlib.util.module_from_spec(spec)
loader.exec_module(w)
class Test(unittest.TestCase):
    def args(self,*args): return w.parser().parse_args(args)
    def run_fake(self,args, statuses):
        calls=[]
        def fake(cmd,**kwargs):
            calls.append(cmd)
            status=statuses.pop(0)
            if status==200:
                if "--output" in cmd: Path(cmd[cmd.index("--output")+1]).write_text('{"ok":true}')
                return subprocess.CompletedProcess(cmd,0,"","")
            return subprocess.CompletedProcess(cmd,1,"",f"Error: Service returned HTTP {status} (response body suppressed).")
        with patch.object(w,"private_client",return_value="/private/gc-services"),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            try: w.execute(self.args(*args),runner=fake,sleep=lambda _:None); error=None
            except w.Failure as e: error=str(e)
        return calls,error
    def test_routes(self):
        for service,version,path in [("plane","v1","workspaces/example/projects/")]:
            calls,err=self.run_fake([service,"get",path,"--api-version",version],[200])
            self.assertIsNone(err); self.assertEqual(calls[0][4],"/api/"+version+"/"+path)
    def test_unsafe_paths(self):
        for p in ("../x","%252e%252e/x","https://example.org/x","/x","x#fragment","a%2fb%2f%2fc","api/v1/projects"):
            with self.assertRaises(w.Failure): w.plan(self.args("plane","get",p))
    def test_workspace_and_version(self):
        with self.assertRaises(w.Failure): w.plan(self.args("plane","get","workspaces/"))
        for args in [("plane","get","workspaces/x/projects/","--api-version","v2"),("vikunja","get","projects")]:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): self.args(*args)
    def test_direct_scope_rejected(self):
        a=self.args("plane","get","workspaces/x/projects/"); a.service="vikunja"
        with self.assertRaises(w.Failure): w.plan(a)
    def test_retry_reads_only(self):
        calls,e=self.run_fake(["plane","get","workspaces/x/projects/"],[503,200])
        self.assertEqual(len(calls),2); self.assertIsNone(e)
        calls,e=self.run_fake(["plane","get","workspaces/x/projects/"],[503,503])
        self.assertEqual(len(calls),2); self.assertIsNotNone(e)
    def test_no_retry_auth_permission_rate_limit(self):
        for status in (401,403,404,405,409,429):
            calls,e=self.run_fake(["plane","get","workspaces/x/projects/"],[status])
            self.assertEqual(len(calls),1); self.assertIn(str(status),e)
    def test_unqualified_writes_never_reach_transport(self):
        for method in ("post","put","patch","delete"):
            for path in ("workspaces/x/projects/p/work-items/","workspaces/x/projects/p/work-items/i/","workspaces/x/projects/p/work-items/i/comments/","workspaces/x/projects/","workspaces/x/projects/p/issues/","workspaces/x/projects/p/%77ork-items/"):
                with self.subTest(method=method,path=path):
                    calls,e=self.run_fake(["plane",method,path,"--apply","--allow-delete","--confirm-impact"],[])
                    self.assertEqual(calls,[])
                    self.assertIn("live write admission unqualified",e)
    def test_unqualified_write_stops_before_credential_client_or_payload(self):
        with patch.object(w,"private_client",side_effect=AssertionError("client touched")):
            with self.assertRaisesRegex(w.Failure,"live write admission unqualified"):
                w.execute(self.args("plane","post","workspaces/x/projects/p/work-items/","--apply","--data-file","/missing"))
    def test_dry_run_cannot_become_live_even_with_apply(self):
        for method in ("post","put","patch","delete"):
            calls,e=self.run_fake(["plane",method,"workspaces/x/projects/p/work-items/","--apply","--allow-delete","--confirm-impact","--dry-run"],[200])
            self.assertIsNone(e)
            self.assertEqual(len(calls),1)
            self.assertIn("--dry-run",calls[0])
            self.assertNotIn("--confirm-write",calls[0])
    def test_write_and_delete_gates(self):
        for args in [("plane","post","workspaces/x/projects/p/work-items/"),("plane","delete","workspaces/x/projects/p/work-items/i/","--apply")]:
            with self.assertRaises(w.Failure): w.plan(self.args(*args))
        calls,e=self.run_fake(["plane","delete","workspaces/x/projects/p/work-items/i/","--apply","--allow-delete"],[])
        self.assertEqual(calls,[])
        self.assertIn("live write admission unqualified",e)
    def test_dry_run(self):
        calls,e=self.run_fake(["plane","post","workspaces/x/projects/","--dry-run"],[200])
        self.assertIn("--dry-run",calls[0]); self.assertNotIn("--confirm-write",calls[0])
    def test_public_scope(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): self.args("plane","get","workspaces/x/projects/","--public")
    def test_environment(self):
        with patch.dict(w.os.environ,{"PLANE_API_KEY":"synthetic","VIKUNJA_API_TOKEN":"synthetic","PLANE_API_URL":"https://invalid"}):
            e=w.environment()
            self.assertNotIn("PLANE_API_KEY",e); self.assertNotIn("VIKUNJA_API_TOKEN",e); self.assertNotIn("PLANE_API_URL",e)
if __name__=="__main__": unittest.main()

