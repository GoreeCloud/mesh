"""Synthetic and offline SearXNG Mesh client tests."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

spec=importlib.util.spec_from_file_location("gc_searxng",Path(__file__).with_name("gc-searxng.py"))
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
class MeshSearchTests(unittest.TestCase):
    def test_route_scope(self):
        for bad in ["127.0.0.1","100.74.1.2","https://example.invalid","::1"]:
            with patch.object(mod.subprocess,"run") as call,self.assertRaises(SystemExit):
                mod.verify_route(bad)
            call.assert_not_called()
        for iface in ["eth0","lo","wt0"]:
            response=subprocess.CompletedProcess([],0,json.dumps([{"dev":iface}]).encode(),b"")
            with patch.object(mod.subprocess,"run",return_value=response):
                if iface=="wt0": self.assertEqual(mod.verify_route("100.73.1.2"),"100.73.1.2")
                else:
                    with self.assertRaises(SystemExit):mod.verify_route("100.73.1.2")
    def test_private_query_and_output(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t); q=d/"query";q.write_text("synthetic test");q.chmod(0o600)
            self.assertEqual(mod.query_bytes(q),b"synthetic test")
            q.chmod(0o644)
            with self.assertRaises(SystemExit):mod.query_bytes(q)
            link=d/"link";link.symlink_to(q)
            with self.assertRaises(SystemExit):mod.query_bytes(link)
            with self.assertRaises(SystemExit):mod.private_parent(q)
            mod.private_parent(d/"new")
    def test_transport_fixed_tls_and_query_stdin(self):
        def fixture(args,**kw):
            self.assertEqual(kw["input"],b"synthetic test")
            self.assertNotIn("synthetic test",args)
            self.assertEqual(args[1],"--disable")
            self.assertIn("searxng.goreecloud.com:443:100.73.1.2",args)
            self.assertIn("https://searxng.goreecloud.com/search",args)
            self.assertNotIn("--insecure",args)
            self.assertNotIn("--location",args)
            Path(args[args.index("--output")+1]).write_bytes(b'{"results":[{}]}')
            return subprocess.CompletedProcess(args,0,b"200 0",b"")
        with tempfile.TemporaryDirectory() as t,patch.object(mod.subprocess,"run",side_effect=fixture):
            self.assertEqual(mod.request_search("100.73.1.2",b"synthetic test",t),(b'{"results":[{}]}',1))
    def test_denials_and_tls_failure(self):
        for code in [b"403 0",b"429 0",b"200 60",b"302 0"]:
            with tempfile.TemporaryDirectory() as t,patch.object(mod.subprocess,"run",return_value=subprocess.CompletedProcess([],0,code,b"")),self.assertRaises(SystemExit):
                mod.request_search("100.73.1.2",b"fixture",t)
if __name__=="__main__":unittest.main()
