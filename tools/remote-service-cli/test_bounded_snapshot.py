"""Synthetic bounded DAV response tests; no service credentials or real data."""
import importlib.util
import importlib.machinery
import io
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
    headers={"ETag":'"revision"',"OC-FileId":"fixture!file"}
    def __init__(self,body):
        self.body=body
        self.reads=[]
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self,n):
        self.reads.append(n)
        return self.body[:n]

class Bounds(unittest.TestCase):
    def args(self,root,**kw):
        values=dict(service="opencloud",action="snapshot",path="/dav/spaces/fixture/GoreeCloud/sample.md",output=root/"output",input=None,backup=None,expected_etag=None,expected_id=None,dry_run=False,max_bytes=8)
        values.update(kw)
        return SimpleNamespace(**values)
    def run_snapshot(self,root,body,limit=8,metadata=None):
        drive=Response(metadata if metadata is not None else b'{"value":[{"id":"fixture","driveType":"personal"}]}')
        file=Response(body)
        with patch.object(mod,"credential",return_value={"username":"fixture","secret":"fixture"}),patch.object(mod,"opener",return_value=SimpleNamespace(open=Mock(side_effect=[drive,file]))):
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
            with patch.object(mod,"credential",return_value={"username":"fixture","secret":"fixture"}),patch.object(mod,"opener",return_value=SimpleNamespace(open=op)):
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
    def test_default_preserves_previous_response_cap(self):
        response=Response(b"fixture")
        with patch.object(mod,"opener",return_value=SimpleNamespace(open=Mock(return_value=response))):
            mod.dav_exchange("GET","/fixture",{"username":"fixture","secret":"fixture"})
        self.assertEqual(response.reads,[32*1024*1024+1])
    def test_dry_run_no_credential_or_network(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(mod,"credential") as cred,patch.object(mod,"opener") as op:
                mod.transfer(self.args(Path(d),dry_run=True))
                cred.assert_not_called();op.assert_not_called()

if __name__=="__main__":unittest.main()
