"""Synthetic bounded DAV response tests; no service credentials or real data."""
import importlib.util
import importlib.machinery
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace

loader=importlib.machinery.SourceFileLoader("bounded_fixture",str(Path(__file__).with_name("gc-services.py")))
mod=importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name,loader))
loader.exec_module(mod)

class Response:
    status=200
    def __init__(self,body):
        self.headers=Message()
        self.headers["ETag"]='"revision"'
        self.headers["OC-FileId"]="fixture!file"
        self.body=body
        self.reads=[]
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self,n):
        self.reads.append(n)
        return self.body[:n]

# Signing in is tested in test_drive_store.py.
mod.identity_token=lambda cfg:cfg["_token"]

class Bounds(unittest.TestCase):
    def args(self,root,**kw):
        values=dict(service="drive",action="snapshot",path="/dav/spaces/fixture/sample.md",output=root/"output",input=None,backup=None,expected_etag=None,expected_id=None,dry_run=False,max_bytes=8)
        values.update(kw)
        return SimpleNamespace(**values)
    def run_snapshot(self,root,body,limit=8,metadata=None):
        me=Response(b'{"id":"program"}');drive=Response(metadata if metadata is not None else b'{"value":[{"id":"fixture","driveType":"personal","owner":{"user":{"id":"owner"}}}]}')
        file=Response(body)
        with patch.object(mod,"credential",return_value={"client_id":"fixture","secret":"fixture","_token":"t"*32}),patch.object(mod,"opener",return_value=SimpleNamespace(open=Mock(side_effect=[me,drive,file]))):
            mod.transfer(self.args(root,max_bytes=limit))
        return drive,file
    def test_exact_bound_and_metadata_bound(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);drive,file=self.run_snapshot(root,b"12345678")
            self.assertEqual(drive.reads,[mod.PERSONAL_SPACE_MAX+1])
            self.assertEqual(file.reads,[9])
            self.assertEqual((root/"output").read_bytes(),b"12345678")
    def test_oversize_refuses_without_output(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaisesRegex(SystemExit,"response exceeds operation limit"):
                self.run_snapshot(root,b"123456789")
            self.assertFalse((root/"output").exists())
    def test_oversize_metadata_refuses_before_file_request(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);drive=Response(b"x"*(mod.PERSONAL_SPACE_MAX+1));op=Mock(return_value=drive)
            with patch.object(mod,"credential",return_value={"client_id":"fixture","secret":"fixture","_token":"t"*32}),patch.object(mod,"opener",return_value=SimpleNamespace(open=op)):
                with self.assertRaises(SystemExit):mod.transfer(self.args(root))
            self.assertEqual(op.call_count,1)
            self.assertEqual(drive.reads,[mod.PERSONAL_SPACE_MAX+1])
            self.assertFalse((root/"output").exists())
    def test_invalid_limits_or_routes_refused_before_credential(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(mod,"credential") as cred:
                for kw in [{"max_bytes":0},{"max_bytes":2097153},{"max_bytes":True},{"action":"replace"},{"action":"list"},{"service":"paperless"}]:
                    with self.subTest(kw=kw),self.assertRaises(SystemExit):mod.transfer(self.args(root,**kw))
                cred.assert_not_called()
    def test_file_limit_is_the_same_both_ways(self):
        self.assertEqual((mod.FILE_LIMIT,mod.DAV_MAX_RESPONSE),(64*1024*1024,)*2)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"build"
            with path.open("wb") as f:f.truncate(mod.FILE_LIMIT)
            self.assertEqual(len(mod.bounded_input(path)),mod.FILE_LIMIT)
            with path.open("wb") as f:f.truncate(mod.FILE_LIMIT+1)
            with self.assertRaisesRegex(SystemExit,"64 MiB"):mod.bounded_input(path)
    def test_default_response_cap(self):
        response=Response(b"fixture")
        with patch.object(mod,"opener",return_value=SimpleNamespace(open=Mock(return_value=response))):
            mod.dav_exchange("GET","/fixture",{"client_id":"fixture","secret":"fixture","_token":"t"*32})
        self.assertEqual(response.reads,[64*1024*1024+1])
    def test_dry_run_no_credential_or_network(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(mod,"credential") as cred,patch.object(mod,"opener") as op:
                mod.transfer(self.args(Path(d),dry_run=True))
                cred.assert_not_called();op.assert_not_called()


class LocalHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path=="/graph/v1.0/me":
            body=b'{"id":"program"}';declared=len(body)
        elif self.path=="/graph/v1.0/me/drives":
            body=b'{"value":[{"id":"fixture","driveType":"personal","owner":{"user":{"id":"owner"}}}]}'
            declared=len(body)
        else:
            body,declared=type(self).fixture
        self.send_response(200)
        self.send_header("ETag",'"revision"')
        self.send_header("OC-FileId","fixture!file")
        if declared is not None:self.send_header("Content-Length",str(declared))
        self.end_headers()
        self.wfile.write(body)

class LoopbackBounds(unittest.TestCase):
    def test_real_http_exact_oversize_and_truncated(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),LocalHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            origin=f"http://127.0.0.1:{server.server_port}"
            service=mod.SERVICES["drive"]
            with patch.dict(mod.SERVICES,{"drive":(origin,*service[1:])}),patch.object(mod,"credential",return_value={"client_id":"fixture","secret":"fixture","_token":"t"*32}):
                for body,declared,ok in [(b"12345678",8,True),(b"123456789",9,False),(b"1234",8,False),(b"123456789",None,False)]:
                    with self.subTest(declared=declared,bytes=len(body)),tempfile.TemporaryDirectory() as d:
                        root=Path(d);LocalHandler.fixture=(body,declared)
                        args=Bounds().args(root)
                        if ok:
                            mod.transfer(args)
                            self.assertEqual((root/"output").read_bytes(),body)
                        else:
                            with self.assertRaises(SystemExit):mod.transfer(args)
                            self.assertFalse((root/"output").exists())
        finally:
            server.shutdown();server.server_close();thread.join(timeout=2)

if __name__=="__main__":unittest.main()
