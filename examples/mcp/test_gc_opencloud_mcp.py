"""Offline tests; no enrolled credentials, host operations, or real OpenCloud."""
import hashlib
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest

SOURCE=Path(__file__).with_name("gc-opencloud-mcp.py")
m=runpy.run_path(str(SOURCE))
Bridge=m["Bridge"]
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.b=Bridge.__new__(Bridge)
        self.b.allowed=frozenset({"example.md"})
        self.b.directories=frozenset()
        self.b.names={"opencloud_read","opencloud_stat","opencloud_read_page","opencloud_allowed_paths","opencloud_patch_text"}
        self.b.base=Path(self.tmp.name)
        self.b.ready=self.b.started=False
        self.original=("A🌱 café\n"*5000).encode()
        self.data=self.original
        self.tag='"revision-1"'
        self.calls=[]
        self.b.run=self.fake
    def meta(self):
        return {"etag":self.tag,"file_id":"test-space!file","size":len(self.data),"sha256":hashlib.sha256(self.data).hexdigest()}
    def fake(self,*a):
        self.calls.append(a)
        if a[:4]==("api","opencloud","GET","/graph/v1.0/me/drives"):
            Path(a[a.index("--output")+1]).write_text(json.dumps({"value":[{"id":"test-space","driveType":"personal"}]}))
            return b""
        self.assertEqual(a[0:2],("transfer","opencloud"))
        self.assertEqual(a[a.index("--path")+1],"/dav/spaces/test-space/GoreeCloud/example.md")
        if a[2]=="snapshot":
            Path(a[a.index("--output")+1]).write_bytes(self.data)
            return json.dumps(self.meta()).encode()
        if a[2]=="replace":
            self.assertEqual(a[a.index("--expected-etag")+1],self.tag)
            self.assertEqual(a[a.index("--expected-id")+1],"test-space!file")
            Path(a[a.index("--backup")+1]).write_bytes(self.data)
            self.data=Path(a[a.index("--input")+1]).read_bytes()
            self.tag='"revision-2"'
            return json.dumps({"status":"verified",**self.meta()}).encode()
        self.fail("Unexpected CLI operation")
    def pinned(self):
        return {k:self.meta()[k] for k in ("etag","file_id")}
    def test_scope_and_schema(self):
        for p in ("../example.md","other.md","/example.md","%2e%2e/example.md"):
            with self.assertRaises(ValueError): self.b.operation("opencloud_stat",{"path":p})
        with self.assertRaises(ValueError): self.b.operation("opencloud_stat",{"path":"example.md","extra":"bad"})
        self.assertEqual(self.calls,[])
        self.assertEqual(self.b.operation("opencloud_allowed_paths",{}),{"paths":["example.md"],"live_listing":False})
    def test_protocol_initialization(self):
        def req(method,params=None):
            return self.b.handle({"jsonrpc":"2.0","id":1,"method":method,"params":params or {}})
        self.assertIn("error",req("tools/list"))
        self.assertEqual(req("initialize",{"protocolVersion":"2025-06-18"})["result"]["serverInfo"]["version"],"0.3.0")
        self.b.handle({"jsonrpc":"2.0","method":"notifications/initialized"})
        tools=req("tools/list")["result"]["tools"]
        self.assertNotIn("opencloud_delete",{x["name"] for x in tools})
    def test_pagination_integrity(self):
        meta=self.b.operation("opencloud_stat",{"path":"example.md"})
        self.assertEqual(meta["characters"],len(self.data.decode()))
        chunks=[];offset=0
        while offset is not None:
            r=self.b.operation("opencloud_read_page",{"path":"example.md","offset":str(offset),**self.pinned()})
            self.assertLessEqual(len(r["text"]),4096)
            chunks.append(r["text"]);offset=r["next_offset"]
        self.assertEqual("".join(chunks).encode(),self.data)
    def test_stale_and_invalid_offsets(self):
        for offset in ("-1","01","9999999"):
            with self.assertRaises(ValueError): self.b.operation("opencloud_read_page",{"path":"example.md","offset":offset,**self.pinned()})
        with self.assertRaises(ValueError): self.b.operation("opencloud_read_page",{"path":"example.md","offset":"0","etag":'"old"',"file_id":"test-space!file"})
    def test_unicode_patch_and_recovery(self):
        r=self.b.operation("opencloud_patch_text",{"path":"example.md","start":"1","end":"2","text":"🧪",**self.pinned()})
        self.assertEqual(self.data.decode(),"A🧪"+self.original.decode()[2:])
        self.assertEqual((self.b.base/r["recovery_id"]/"original").read_bytes(),self.original)
    def test_invalid_patch_and_read_only(self):
        with self.assertRaises(ValueError): self.b.operation("opencloud_patch_text",{"path":"example.md","start":"2","end":"1","text":"x",**self.pinned()})
        self.b.names.remove("opencloud_patch_text")
        with self.assertRaises(ValueError): self.b.operation("opencloud_patch_text",{"path":"example.md","start":"0","end":"0","text":"x",**self.pinned()})
        self.assertEqual(self.data,self.original)
        self.assertFalse(any(a[:3]==("transfer","opencloud","replace") for a in self.calls))
    def test_directory_allowlist_independent(self):
        self.b.directories=frozenset({"."})
        self.b.names.add("opencloud_list_directory")
        def listing(*a):
            if a[0]=="api": return self.fake(*a)
            self.assertEqual(a[:3],("transfer","opencloud","list"))
            self.assertEqual(a[a.index("--path")+1],"/dav/spaces/test-space/GoreeCloud")
            Path(a[a.index("--output")+1]).write_text(json.dumps({"entries":[{"name":"example.md","type":"file"}],"depth":1,"count":1}))
            return b""
        self.b.run=listing
        self.b.allowed=frozenset()
        result=self.b.operation("opencloud_list_directory",{"directory":"."})
        self.assertEqual(result["count"],1)
        with self.assertRaises(ValueError): self.b.operation("opencloud_stat",{"path":"example.md"})
        with self.assertRaises(ValueError): self.b.operation("opencloud_list_directory",{"directory":"other"})
    def test_listing_rejects_invalid_child(self):
        self.b.directories=frozenset({"."})
        self.b.names.add("opencloud_list_directory")
        def listing(*a):
            if a[0]=="api": return self.fake(*a)
            Path(a[a.index("--output")+1]).write_text(json.dumps({"entries":[{"name":"../outside","type":"file"}],"depth":1,"count":1}))
            return b""
        self.b.run=listing
        with self.assertRaises(ValueError): self.b.operation("opencloud_list_directory",{"directory":"."})
if __name__=="__main__":
    unittest.main()
