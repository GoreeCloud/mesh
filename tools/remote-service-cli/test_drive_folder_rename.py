"""Synthetic transport tests for guarded flat-folder rename."""
import hashlib
import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

spec=importlib.util.spec_from_file_location("folder_cli",Path(__file__).with_name("gc-services.py"))
cli=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
SPACE="storage$space"
P="/dav/spaces/"+SPACE+"/docs"
S=P+"/old"
D=P+"/new%20name"
OC="{http://owncloud.org/ns}"
DAV="{DAV:}"

class FolderRename(unittest.TestCase):
    def setUp(self):
        w=TemporaryDirectory(); self.addCleanup(w.cleanup); self.w=Path(w.name)
        self.folders={P:("parent",'"p"'),S:("folder",'"r1"')}
        self.files={S+"/a.md":("a",'"a"',b"alpha"),S+"/b.md":("b",'"b"',b"beta")}
        self.calls=[]; self.corrupt=False; self.collision=False; self.uncertain=False; self.keep=False
        self.change=False; self.bad_id=False; self.bad_permission=False; self.permission_drift=False
        for p in (patch.object(cli,"store_credential",return_value={}),
                  patch.object(cli,"opened_space"),
                  patch.object(cli,"dav_exchange",side_effect=self.exchange)):
            m=p.start(); self.addCleanup(p.stop)
            if p.attribute=="opened_space": self.scope=m
        self.args=SimpleNamespace(service="drive",action="folder-snapshot",path=S,output=self.w/"snapshot",
            input=None,backup=None,new_name=None,expected_sha256=None,expected_etag=None,expected_id=None,
            dry_run=False,confirm_write=False,confirm_delete=False,accept_nonatomic_create=False,
            accept_nonatomic_delete=False,accept_nonatomic_rename=False,max_bytes=None)

    def xml(self,path,depth):
        root=ET.Element(DAV+"multistatus")
        allpaths=list(self.folders)+list(self.files)
        for name in allpaths:
            if name!=path and not (depth=="1" and name.rsplit("/",1)[0]==path): continue
            r=ET.SubElement(root,DAV+"response"); ET.SubElement(r,DAV+"href").text=name
            ps=ET.SubElement(r,DAV+"propstat"); p=ET.SubElement(ps,DAV+"prop")
            ET.SubElement(ps,DAV+"status").text="HTTP/1.1 200 OK"
            ty=ET.SubElement(p,DAV+"resourcetype")
            if name in self.folders:
                ET.SubElement(ty,DAV+"collection")
                fid,tag=self.folders[name]
            else: fid,tag,_=self.files[name]
            ET.SubElement(p,DAV+"getetag").text=tag
            ET.SubElement(p,OC+"id").text=("other!" if self.bad_id else SPACE+"!")+fid
            ET.SubElement(p,OC+"permissions").text="RDNVW" if not self.bad_permission and not (self.permission_drift and name.startswith(D+"/")) else ("R" if self.permission_drift else "")
        return ET.tostring(root)

    def exchange(self,method,path,cfg,body=None,headers=None,allow_not_found=False,**kw):
        self.calls.append((method,path))
        if method=="PROPFIND":
            if path not in self.folders and path not in self.files:
                if allow_not_found:return 404,{},b""
                raise SystemExit("not found")
            if self.change and self.args.backup and self.args.backup.exists():
                self.files[S+"/a.md"]=("a",'"a"',b"changed")
            return 207,{},self.xml(path,headers["Depth"])
        if method=="GET":
            fid,tag,data=self.files[path]
            return 200,{"ETag":tag,"OC-FileId":SPACE+"!"+fid},data
        if method=="MOVE":
            self.assertEqual(headers,{"Destination":cli.SERVICES["drive"][0]+D,"Overwrite":"F","If-Match":'"r1"'})
            self.assertEqual(self.args.backup.read_bytes(),self.args.input.read_bytes())
            if self.uncertain: raise SystemExit("uncertain")
            if self.collision:
                self.folders[D]=("other",'"x"'); raise SystemExit("HTTP 412")
            self.folders[D]=(self.folders[S][0],'"r2"')
            if not self.keep: del self.folders[S]
            for child in list(self.files):
                if child.startswith(S+"/"):
                    self.files[D+child[len(S):]]=self.files.pop(child)
            if self.corrupt:self.files[D+"/a.md"]=("wrong",'"x"',b"bad")
            return 201,{},b""
        self.fail("unexpected request")

    def run_op(self):
        with redirect_stdout(io.StringIO()) as out: cli.transfer(self.args)
        return out.getvalue()

    def prepare(self):
        receipt=json.loads(self.run_op())
        self.assertEqual(receipt["files"],2)
        self.args.action="rename-folder"; self.args.input=self.args.output; self.args.output=None
        self.args.expected_sha256=receipt["sha256"]; self.args.backup=self.w/"backup"
        self.args.new_name="new name"; self.args.confirm_write=True; self.args.accept_nonatomic_rename=True
        self.calls.clear()

    def moves(self):return sum(x[0]=="MOVE" for x in self.calls)

    def test_success_preserves_ids_and_bytes(self):
        self.prepare(); receipt=json.loads(self.run_op())
        self.assertEqual(receipt["status"],"verified_folder_renamed")
        self.assertFalse(receipt["atomic"]); self.assertEqual(self.moves(),1)
        self.assertEqual(self.files[D+"/a.md"][2],b"alpha")
        self.assertEqual(self.folders[D][0],"folder")
        self.assertEqual(self.args.backup.stat().st_mode & 0o777,0o600)

    def test_dry_run_no_transport(self):
        self.prepare(); self.args.dry_run=True; self.run_op()
        self.assertEqual(self.calls,[]); self.assertFalse(self.args.backup.exists())

    def test_refuse_stale_content_even_same_etag(self):
        self.prepare(); self.files[S+"/a.md"]=("a",'"a"',b"changed")
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),0); self.assertFalse(self.args.backup.exists())

    def test_source_change_after_backup(self):
        self.prepare(); self.change=True
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),0); self.assertTrue(self.args.backup.exists())

    def test_collision_and_ambiguous_name(self):
        self.prepare(); self.folders[P+"/NEW%20NAME"]=("other",'"x"')
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),0)

    def test_nested_folder_refused(self):
        self.folders[S+"/nested"]=("nested",'"x"')
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),0)

    def test_bad_id_or_permission(self):
        for flag in ("bad_id","bad_permission"):
            setattr(self,flag,True)
            with self.assertRaises(SystemExit):self.run_op()
            setattr(self,flag,False)
        self.assertEqual(self.moves(),0)

    def test_wrong_review_digest_or_missing_ack(self):
        self.prepare(); digest=self.args.expected_sha256
        self.args.expected_sha256="a"*64
        with self.assertRaises(SystemExit):self.run_op()
        self.args.expected_sha256=digest; self.args.accept_nonatomic_rename=False
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.calls,[])

    def test_destination_race_no_retry(self):
        self.prepare(); self.collision=True
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),1); self.assertIn(S,self.folders)
        self.assertEqual(self.folders[D][0],"other")

    def test_transport_failure_no_retry(self):
        self.prepare(); self.uncertain=True
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),1); self.assertTrue(self.args.backup.exists())

    def test_readback_corruption_no_rollback(self):
        self.prepare(); self.corrupt=True
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),1); self.assertTrue(self.args.backup.exists())

    def test_child_permissions_mismatch_no_rollback(self):
        self.prepare(); self.permission_drift=True
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),1); self.assertTrue(self.args.backup.exists())

    def test_old_path_still_present(self):
        self.prepare(); self.keep=True
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.moves(),1)

    def test_scope_denied_before_transport(self):
        self.scope.side_effect=SystemExit("scope denied")
        with self.assertRaises(SystemExit):self.run_op()
        self.assertEqual(self.calls,[])

if __name__=="__main__":unittest.main()

