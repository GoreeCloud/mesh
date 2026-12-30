"""Guarded rename tests using synthetic in-memory DAV and real private backups."""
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

spec = importlib.util.spec_from_file_location("rename_cli", Path(__file__).with_name("gc-services.py"))
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
SPACE = "storage$space"
PARENT = "/dav/spaces/" + SPACE + "/docs"
SOURCE = PARENT + "/old.md"
DEST = PARENT + "/new%20name.md"
ORIGINAL = b"synthetic\n"
TAG, ID = '"r1"', SPACE + "!file"


class Rename(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.args = SimpleNamespace(service="drive", action="rename", path=SOURCE,
            new_name="new name.md", input=None, output=None, backup=self.root / "backup",
            expected_etag=TAG, expected_id=ID, confirm_delete=False, confirm_write=True,
            accept_nonatomic_create=False, accept_nonatomic_delete=False,
            accept_nonatomic_rename=True, dry_run=False, max_bytes=None)
        self.files = {SOURCE: (TAG, ID, ORIGINAL)}
        self.folders = set()
        self.calls = []
        self.list_count = 0
        self.move_error = None
        self.corrupt = False
        self.wrong_id = False
        self.keep_source = False
        self.changed = False
        self.destination_race = False
        for p in (patch.object(cli, "store_credential", return_value={}),
                  patch.object(cli, "opened_space"),
                  patch.object(cli, "dav_exchange", side_effect=self.exchange)):
            mocked = p.start()
            self.addCleanup(p.stop)
            if p.attribute == "opened_space":
                self.scope = mocked

    def listing(self):
        root = ET.Element("{DAV:}multistatus")
        for path in [PARENT, *self.files, *self.folders]:
            response = ET.SubElement(root, "{DAV:}response")
            ET.SubElement(response, "{DAV:}href").text = path
            ps = ET.SubElement(response, "{DAV:}propstat")
            prop = ET.SubElement(ps, "{DAV:}prop")
            kind = ET.SubElement(prop, "{DAV:}resourcetype")
            if path == PARENT or path in self.folders:
                ET.SubElement(kind, "{DAV:}collection")
            ET.SubElement(ps, "{DAV:}status").text = "HTTP/1.1 200 OK"
        return ET.tostring(root)

    def exchange(self, method, path, cfg, body=None, headers=None, allow_not_found=False, **kw):
        self.calls.append((method, path, headers))
        if method == "PROPFIND":
            self.list_count += 1
            if self.changed and self.list_count == 2:
                self.files[SOURCE] = ('"r2"', ID, b"concurrent edit")
            return 207, {}, self.listing()
        if method == "GET":
            if path not in self.files:
                if allow_not_found:
                    return 404, {}, b""
                raise SystemExit("not found")
            tag, fid, value = self.files[path]
            return 200, {"ETag": tag, "OC-FileId": fid}, value
        if method == "MOVE":
            self.assertEqual(path, SOURCE)
            self.assertEqual(headers, {"Destination": cli.SERVICES["drive"][0] + DEST,
                                       "Overwrite": "F", "If-Match": TAG})
            self.assertEqual(self.args.backup.read_bytes(), ORIGINAL)
            if self.destination_race:
                self.files[DEST] = ('"other"', SPACE+"!other", b"other")
                raise SystemExit("HTTP 412")
            if self.move_error:
                raise SystemExit(self.move_error)
            old = self.files[SOURCE]
            if not self.keep_source:
                self.files.pop(SOURCE)
            self.files[DEST] = ('"r2"', SPACE+"!wrong" if self.wrong_id else old[1],
                                b"corrupted" if self.corrupt else old[2])
            return 201, {}, b""
        self.fail("unexpected method")

    def run_rename(self):
        with redirect_stdout(io.StringIO()) as out:
            cli.transfer(self.args)
        return out.getvalue()

    def assert_no_move(self):
        self.assertFalse(any(c[0]=="MOVE" for c in self.calls))

    def test_success(self):
        receipt = json.loads(self.run_rename())
        self.assertEqual(receipt["status"], "verified_renamed")
        self.assertFalse(receipt["atomic"])
        self.assertEqual(receipt["file_id"], ID)
        self.assertEqual(receipt["sha256"], hashlib.sha256(ORIGINAL).hexdigest())
        self.assertEqual(receipt["backup_sha256"], receipt["sha256"])
        self.assertEqual(self.args.backup.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(SOURCE, self.files)
        self.assertEqual(self.files[DEST][2], ORIGINAL)
        self.scope.assert_called_once()

    def test_dry_run_no_access(self):
        self.args.dry_run = True
        self.assertIn("no network", self.run_rename())
        self.assertEqual(self.calls, [])
        self.scope.assert_not_called()
        self.assertFalse(self.args.backup.exists())

    def test_invalid_inputs(self):
        for name in ("", ".", "..", "a/b", "a\\b", "%2e", "x?y", "x#y",
                     " bad", "bad ", "x\n", "x\x7f", "x"*256, "old.md", "OLD.MD"):
            with self.subTest(name=name):
                self.args.new_name = name
                with self.assertRaises(SystemExit):
                    self.run_rename()
        self.assertEqual(self.calls, [])

    def test_missing_confirmation(self):
        for field in ("confirm_write", "accept_nonatomic_rename"):
            setattr(self.args, field, False)
            with self.assertRaises(SystemExit):
                self.run_rename()
            setattr(self.args, field, True)
        self.assertEqual(self.calls, [])

    def test_bad_path_or_revision(self):
        for field,value in (("path", "/other/old.md"), ("path", PARENT+"/../old.md"),
                            ("expected_etag", "*"), ("expected_id", "other!file")):
            old = getattr(self.args,field)
            setattr(self.args,field,value)
            with self.assertRaises(SystemExit):
                self.run_rename()
            setattr(self.args,field,old)
        self.assertEqual(self.calls, [])

    def test_existing_backup_refused(self):
        self.args.backup.write_bytes(b"existing")
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assertEqual(self.args.backup.read_bytes(), b"existing")
        self.assertEqual(self.calls, [])

    def test_unsafe_backup_parent_refused(self):
        self.root.chmod(0o755)
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assertEqual(self.calls, [])

    def test_stale_etag_or_wrong_id(self):
        for field,value in (("expected_etag", '"stale"'), ("expected_id", SPACE+"!other")):
            old = getattr(self.args,field)
            setattr(self.args,field,value)
            with self.assertRaises(SystemExit):
                self.run_rename()
            setattr(self.args,field,old)
        self.assert_no_move()
        self.assertFalse(self.args.backup.exists())

    def test_collision_casefold_and_folder(self):
        for target in (DEST, PARENT+"/NEW%20NAME.MD"):
            self.files[target] = ('"r3"', SPACE+"!other", b"other")
            with self.assertRaises(SystemExit):
                self.run_rename()
            self.assertEqual(self.files.pop(target)[2], b"other")
        self.folders.add(DEST)
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assert_no_move()

    def test_source_folder_refused(self):
        self.files.clear()
        self.folders.add(SOURCE)
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assert_no_move()

    def test_source_change_after_backup(self):
        self.changed = True
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assert_no_move()
        self.assertEqual(self.args.backup.read_bytes(), ORIGINAL)

    def test_server_collision_does_not_retry(self):
        self.destination_race = True
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assertEqual(sum(c[0]=="MOVE" for c in self.calls), 1)
        self.assertEqual(self.files[SOURCE][2], ORIGINAL)
        self.assertEqual(self.files[DEST][2], b"other")

    def test_uncertain_move_not_retried(self):
        self.move_error = "transport failure"
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assertEqual(sum(c[0]=="MOVE" for c in self.calls), 1)
        self.assertEqual(self.args.backup.read_bytes(), ORIGINAL)

    def test_readback_mismatch_no_rollback(self):
        for field in ("corrupt", "wrong_id", "keep_source"):
            with self.subTest(field=field):
                self.calls.clear()
                self.files = {SOURCE: (TAG, ID, ORIGINAL)}
                self.args.backup = self.root / field
                setattr(self,field,True)
                with self.assertRaises(SystemExit):
                    self.run_rename()
                setattr(self,field,False)
                self.assertEqual(sum(c[0]=="MOVE" for c in self.calls), 1)
                self.assertEqual(self.args.backup.read_bytes(), ORIGINAL)

    def test_scope_denied_before_dav(self):
        self.scope.side_effect = SystemExit("scope denied")
        with self.assertRaises(SystemExit):
            self.run_rename()
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
