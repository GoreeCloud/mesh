"""Offline fixtures for fixed service-scoped read adapters. No production credentials."""
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

SCRIPT=Path(os.environ.get("GC_CLI_BIN",str(Path(__file__).with_name("gc-services.py"))))
loader=importlib.machinery.SourceFileLoader("gc_scoped_fixture",str(SCRIPT))
spec=importlib.util.spec_from_loader(loader.name,loader)
mod=importlib.util.module_from_spec(spec)
loader.exec_module(mod)

DAV=b'<D:multistatus xmlns:D="DAV:"><D:response><D:href>/</D:href><D:propstat><D:prop><D:current-user-principal><D:href>/fixture/</D:href></D:current-user-principal></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>'
COLL=b'<D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" xmlns:A="urn:ietf:params:xml:ns:carddav"><D:response><D:href>/fixture/</D:href><D:propstat><D:prop><D:resourcetype><D:collection/></D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response><D:response><D:href>/fixture/calendar/</D:href><D:propstat><D:prop><D:resourcetype><D:collection/><C:calendar/></D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response><D:response><D:href>/fixture/contacts/</D:href><D:propstat><D:prop><D:resourcetype><D:collection/><A:addressbook/></D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>'
DENIED=(403,"",b"")
CREDS={"username":"fixture","secret":"synthetic-secret"}

class ScopedTests(unittest.TestCase):
    def test_authentik_fixed_active_nonsuperuser_service_account(self):
        user={"username":"synthetic-user","type":"service_account","is_active":True,"is_superuser":False,"email":"private-fixture"}
        with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(200,"application/json",json.dumps({"user":user}).encode())]) as f:
            result=mod.scoped_read("authentik",CREDS)
            self.assertEqual(result,{"check":"authenticated-service-account","state":"passed"})
            self.assertEqual(f.call_args_list[0].args,("authentik","GET","/api/v3/core/users/me/"))
            self.assertTrue(f.call_args_list[0].kwargs["anonymous_denial"])
            self.assertEqual(f.call_args_list[1].args[3]["Authorization"],"Bearer synthetic-secret")
            self.assertNotIn("private-fixture",str(result))
        for update in [{"is_superuser":True},{"is_active":False},{"type":"internal"},{"username":""}]:
            with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(200,"application/json",json.dumps({"user":{**user,**update}}).encode())]),self.assertRaises(SystemExit):
                mod.scoped_read("authentik",CREDS)

    def test_radicale_fixed_principal_collection_counts_and_no_names(self):
        with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(207,"application/xml",DAV),(207,"application/xml",COLL)]) as f:
            result=mod.scoped_read("radicale",CREDS,"collections")
            self.assertEqual(result,{"check":"scoped-dav-collections","state":"passed","calendars":1,"addressbooks":1})
            self.assertEqual(f.call_args_list[2].args[:3],("radicale","PROPFIND","/fixture/"))
            self.assertEqual(f.call_args_list[2].args[3]["Depth"],"1")
            self.assertNotIn("fixture",str(result))
    def test_radicale_mismatch_and_invalid_xml_refused(self):
        for raw in [DAV.replace(b"/fixture/",b"/other/"),b'<!DOCTYPE test [<!ENTITY example "x">]>'+DAV, DAV.decode().encode("utf-16")]:
            with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(207,"application/xml",raw)]),self.assertRaises(SystemExit):
                mod.scoped_read("radicale",CREDS)
        for raw in [COLL.replace(b"/fixture/calendar/",b"/other/calendar/"),COLL.replace(b"/fixture/calendar/",b"/fixture/../"),COLL.replace(b"/fixture/calendar/",b"/fixture/%5cother/")]:
            with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(207,"application/xml",DAV),(207,"application/xml",raw)]),self.assertRaises(SystemExit):
                mod.scoped_read("radicale",CREDS,"collections")
    def test_ntfy_exact_private_topic_latest_summary(self):
        creds={"topic":"fixture-topic","secret":"synthetic-token"}
        body=b'{"event":"message","topic":"fixture-topic","message":"private content"}\n'
        with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(200,"application/x-ndjson",body)]) as f:
            result=mod.scoped_read("ntfy",creds,"latest-summary")
            self.assertEqual(result,{"check":"protected-topic-read","state":"passed","latest_message_available":True})
            self.assertEqual(f.call_args_list[0].args,("ntfy","GET","/fixture-topic/json?poll=1&since=latest"))
            self.assertNotIn("private content",str(result))
        with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(200,"application/x-ndjson",b"")]):
            self.assertFalse(mod.scoped_read("ntfy",creds,"latest-summary")["latest_message_available"])
        for topic in ["a,b","../../admin","a?x=1","v1"]:
            with patch.object(mod,"scoped_exchange") as f,self.assertRaises(SystemExit):
                mod.scoped_read("ntfy",{**creds,"topic":topic})
            f.assert_not_called()
        with patch.object(mod,"scoped_exchange",side_effect=[DENIED,(200,"application/x-ndjson",body.replace(b"fixture-topic",b"other"))]),self.assertRaises(SystemExit):
            mod.scoped_read("ntfy",creds)
    def test_anonymous_success_fails_closed_and_redirects_not_allowed(self):
        class Response:
            status=200
            def __enter__(self):return self
            def __exit__(self,*args):pass
        class Opener:
            def open(self,*args,**kwargs):return Response()
        with patch.object(mod,"opener",return_value=Opener()),self.assertRaises(SystemExit):
            mod.scoped_exchange("ntfy","GET","/fixture-topic/json?poll=1&since=latest",anonymous_denial=True)
        class Denied:
            def open(self,*args,**kwargs):raise urllib.error.HTTPError("https://example.invalid/",403,"denied",{},None)
        with patch.object(mod,"opener",return_value=Denied()):
            self.assertEqual(mod.scoped_exchange("ntfy","GET","/fixture-topic/json?poll=1&since=latest",anonymous_denial=True),DENIED)
        class Redirect:
            def open(self,*args,**kwargs):raise urllib.error.HTTPError("https://example.invalid/",302,"redirect",{},None)
        with patch.object(mod,"opener",return_value=Redirect()),self.assertRaises(SystemExit):
            mod.scoped_exchange("ntfy","GET","/fixture-topic/json?poll=1&since=latest",anonymous_denial=True)
    def test_generic_api_rejected_and_no_credentials_fails_closed(self):
        with tempfile.TemporaryDirectory() as t:
            env=dict(os.environ,XDG_CONFIG_HOME=t)
            for name in ("authentik","radicale","ntfy"):
                with self.subTest(name=name):
                    cp=subprocess.run([sys.executable,str(SCRIPT),"api",name,"POST","/","--dry-run"],capture_output=True,text=True,timeout=5,env=env)
                    self.assertNotEqual(cp.returncode,0)
                    cp=subprocess.run([sys.executable,str(SCRIPT),"auth-check",name],capture_output=True,text=True,timeout=5,env=env)
                    self.assertNotEqual(cp.returncode,0)
                    self.assertIn("No private credential",cp.stderr)
            cp=subprocess.run([sys.executable,str(SCRIPT),"scoped-read","radicale","latest-summary"],capture_output=True,text=True,timeout=5,env=env)
            self.assertNotEqual(cp.returncode,0)
            self.assertIn("outside service scope",cp.stderr)
if __name__=="__main__":unittest.main()
