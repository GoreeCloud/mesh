"""Exclusive CLI creation: synthetic HTTP contract, no external services."""
import importlib.util
import importlib.machinery
import io
import json
import tempfile
import threading
import unittest
import urllib.parse
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
loader = importlib.machinery.SourceFileLoader("exclusive_cli", str(Path(__file__).with_name("gc-services.py")))
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name,loader))
loader.exec_module(mod)
SPACE="store$space"
ROOT="/dav/spaces/"+SPACE
FOLDER=ROOT+"/Docs"
FILE=FOLDER+"/new.md"
PARENT=SPACE+"!folder"
ID=SPACE+"!new"
CAP="/data/fixture.synthetic.signature"

class Server(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def answer(self,status,body=b"",headers=()):
        self.send_response(status)
        for k,v in headers: self.send_header(k,v)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        if self.command!="HEAD": self.wfile.write(body)
    def record(self):
        self.server.events.append((self.command,urllib.parse.unquote(self.path)))
    def do_GET(self):
        self.record()
        s=self.server
        path=urllib.parse.unquote(self.path)
        if self.headers.get("Authorization")!="Bearer fixture": return self.answer(401)
        if path=="/graph/v1.0/me": return self.answer(200,b'{"id":"program"}')
        if path=="/graph/v1.0/me/drives":
            return self.answer(200,json.dumps({"value":[{"id":SPACE,"driveType":"personal","owner":{"user":{"id":"owner"}}}]}).encode())
        if path!=FILE or s.file is None: return self.answer(404)
        return self.answer(200,s.file, [("ETag",'"revision"'),("OC-FileId",ID if s.mode!="wrong-readback" else SPACE+"!other")])
    def do_PROPFIND(self):
        self.record()
        s=self.server
        self.rfile.read(int(self.headers.get("Content-Length",0)))
        s.parents+=1
        parent=PARENT
        href=FOLDER
        if s.mode=="wrong-parent": parent="other$space!folder"
        if s.mode=="moved-parent" and s.parents>1: parent=SPACE+"!other"
        if s.mode=="wrong-href": href=ROOT+"/Other"
        body=f'<d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:response><d:href>{href}</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype><oc:fileid>{parent}</oc:fileid></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>'.encode()
        self.answer(207,body)
    def do_POST(self):
        self.record()
        s=self.server
        v=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        expected={"item":{"name":"new.md","fileSize":s.size,"@microsoft.graph.conflictBehavior":"fail"}}
        if self.headers.get("Authorization")!="Bearer fixture" or self.headers.get("If-None-Match")!="*" or v!=expected or urllib.parse.unquote(self.path)!=f"/graph/v1.0/drives/{SPACE}/items/{PARENT}/createUploadSession":
            return self.answer(400)
        if s.mode=="race": s.file=b"competing"; return self.answer(412)
        receipt={"uploadUrl":CAP,"protocol":"tus","uploadLength":s.size}
        if s.mode=="legacy": receipt={"uploadUrl":CAP}
        if s.mode=="external": receipt["uploadUrl"]="https://other.invalid"+CAP
        if s.mode=="size": receipt["uploadLength"]+=1
        if s.mode=="query": receipt["uploadUrl"]+="?secret=x"
        body=json.dumps(receipt).encode()
        if s.mode=="duplicate": body=body[:-1]+b',"protocol":"tus"}'
        self.answer(200,body,[("Content-Type","application/json")])
    def do_HEAD(self):
        self.record()
        s=self.server
        if self.path!=CAP or self.headers.get("Authorization"): return self.answer(403)
        self.answer(200,headers=[("Tus-Resumable","1.0.0"),("Upload-Length",str(s.size)),("Upload-Offset","1" if s.mode=="offset" else "0")])
    def do_PATCH(self):
        self.record()
        s=self.server
        if self.path!=CAP or self.headers.get("Authorization") or self.headers.get("Tus-Resumable")!="1.0.0" or self.headers.get("Content-Type")!="application/offset+octet-stream" or self.headers.get("Upload-Offset")!=str(len(s.staged)):
            return self.answer(403)
        data=self.rfile.read(int(self.headers["Content-Length"]))
        if s.mode=="late-race": s.file=b"competing"; return self.answer(412)
        if s.mode=="redirect": return self.answer(307,headers=[("Location",ROOT+"/other")])
        s.staged+=data
        if len(s.staged)==s.size: s.file=s.staged
        hs=[("Tus-Resumable","1.0.0"),("Upload-Offset",str(len(s.staged)))]
        if s.mode!="missing-id": hs.append(("OC-FileId",ID))
        if s.mode=="duplicate-id": hs.append(("OC-FileId",ID))
        self.answer(204,headers=hs)

class ExclusiveCreate(unittest.TestCase):
    def setUp(self):
        s=self.s=ThreadingHTTPServer(("127.0.0.1",0),Server)
        s.events=[];s.mode="ok";s.file=None;s.staged=b"";s.parents=0;s.size=3
        threading.Thread(target=s.serve_forever,daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.input=Path(self.tmp.name)/"input"; self.input.write_bytes(b"abc")
        base=f"http://127.0.0.1:{s.server_port}"
        for p in (patch.dict(mod.SERVICES,{"drive":(base,*mod.SERVICES["drive"][1:])}),patch.object(mod,"store_credential",return_value={}),patch.object(mod,"authorization",return_value="Bearer fixture")):
            p.start();self.addCleanup(p.stop)
    def create(self,**kw):
        a=dict(service="drive",action="create",path=FILE,input=self.input,output=None,backup=None,expected_etag=None,expected_id=None,confirm_delete=False,accept_nonatomic_create=False,accept_nonatomic_delete=False,dry_run=False,confirm_write=True)
        a.update(kw)
        with redirect_stdout(io.StringIO()) as out: mod.transfer(SimpleNamespace(**a))
        return out.getvalue()
    def test_create_receipt_and_readback(self):
        report=json.loads(self.create())
        self.assertEqual(report["file_id"],ID);self.assertEqual(self.s.file,b"abc")
        self.assertTrue(report["atomic"]);self.assertNotIn(CAP,str(report))
        self.assertEqual([m for m,_ in self.s.events].count("POST"),1)
        self.assertEqual([m for m,_ in self.s.events].count("PATCH"),1)
    def test_multi_chunk(self):
        b=b"a"*(1024*1024+3);self.input.write_bytes(b);self.s.size=len(b)
        self.create();self.assertEqual(self.s.file,b)
        self.assertEqual([m for m,_ in self.s.events].count("PATCH"),2)
    def test_local_refusal_and_dry_run(self):
        for kwargs in ({"confirm_write":False},{"accept_nonatomic_create":True},{"path":FOLDER+"/../x"},{"path":FOLDER+"/CON.txt"},{"path":FOLDER+"/x%20y"}):
            with self.assertRaises(SystemExit): self.create(**kwargs)
        self.assertIn("no request",self.create(dry_run=True))
        self.input.write_bytes(b"")
        with self.assertRaises(SystemExit):self.create()
        self.assertEqual(self.s.events,[])
    def test_existing_target(self):
        self.s.file=b"original"
        with self.assertRaises(SystemExit):self.create()
        self.assertEqual(self.s.file,b"original")
        self.assertFalse(any(m in ("POST","PATCH") for m,_ in self.s.events))
    def test_admission_denials(self):
        for mode in ("legacy","external","size","query","duplicate","wrong-parent","wrong-href","moved-parent","offset","race"):
            with self.subTest(mode=mode):
                self.s.mode=mode;self.s.events=[];self.s.parents=0;self.s.file=None
                with self.assertRaises(SystemExit) as e:self.create()
                self.assertNotIn(CAP,str(e.exception))
                self.assertFalse(any(m in ("PUT","PATCH") for m,_ in self.s.events))
                self.assertEqual(self.s.file,b"competing" if mode=="race" else None)
    def test_transfer_denials_no_replay(self):
        for mode in ("late-race","redirect","missing-id","duplicate-id","wrong-readback"):
            with self.subTest(mode=mode):
                self.s.mode=mode;self.s.events=[];self.s.parents=0;self.s.file=None;self.s.staged=b""
                with self.assertRaises(SystemExit) as e:self.create()
                self.assertNotIn(CAP,str(e.exception))
                self.assertEqual([m for m,_ in self.s.events].count("PATCH"),1)
                self.assertFalse(any(m=="PUT" for m,_ in self.s.events))
                if mode=="late-race":self.assertEqual(self.s.file,b"competing")

if __name__=="__main__":unittest.main()
