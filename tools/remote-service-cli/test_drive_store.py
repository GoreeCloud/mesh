"""Drive as the document store: sign-in of a program account and its limits. Synthetic data, no real service."""
import base64
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import time
import urllib.parse
from contextlib import redirect_stdout
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader("drive_fixture", str(Path(__file__).with_name("gc-services.py")))
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(mod)
SECRET, SPACE = subprocess.run(["/usr/bin/openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"], capture_output=True, text=True, check=True).stdout, "storage$space"
drive = lambda id, owner, kind="personal": {"id": id, "driveType": kind, "owner": {"user": {"id": owner}}}
OWN, GIVEN, SHARES = drive("storage$own", "program"), drive(SPACE, "goreecloud"), {"id": "storage$shares", "driveType": "virtual"}


class Server(BaseHTTPRequestHandler):
    def log_message(self, *_): pass

    def answer(self, status, body=b"", **headers):
        self.send_response(status)
        for k, v in headers.items(): self.send_header(k.replace("_", "-"), v)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        s = self.server; body = self.rfile.read(int(self.headers["Content-Length"])); s.seen.append(("POST", self.path, self.headers["Authorization"] or "Bearer none", body))
        self.answer(s.token[0], json.dumps(s.token[1]).encode())

    def do_GET(self):
        s = self.server; s.seen.append(("GET", self.path, self.headers["Authorization"], b""))
        if self.headers["Authorization"] != "Bearer " + "t" * 32: return self.answer(401)
        if self.path == "/graph/v1.0/me": return self.answer(200, b'{"id":"program"}')
        if self.path == "/graph/v1.0/me/drives": return self.answer(200, json.dumps(s.drives).encode())
        if s.busy: s.busy -= 1; return self.answer(425)
        self.answer(200, s.file, ETag='"r1"', OC_FileId=SPACE + "!file") if self.path == "/dav/spaces/" + SPACE + "/a.md" else self.answer(404)

    def do_PUT(self):
        s = self.server; s.seen.append(("PUT", self.path, self.headers["Authorization"], b"")); s.file = self.rfile.read(int(self.headers["Content-Length"])); self.answer(204, ETag='"r2"', OC_FileId=SPACE + "!file")


class Drive(unittest.TestCase):
    def setUp(self):
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), Server); self.s.seen = []; self.s.busy = 0; self.s.drives = {"value": [OWN, GIVEN, SHARES]}; self.s.file = b"rule"
        self.s.token = (200, {"access_token": "t" * 32, "token_type": "Bearer", "expires_in": 300})
        threading.Thread(target=self.s.serve_forever, daemon=True).start(); self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)
        base = "http://127.0.0.1:%d" % self.s.server_port; d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.root = Path(d.name); self.conf = self.root / "conf"; self.conf.mkdir(mode=0o700)
        self.enroll("drive", {"client_id": "drive-programs", "secret": SECRET})
        for p in (patch.object(mod, "CONF", self.conf), patch.object(mod, "IDENTITY_TOKEN", base + "/token"), patch.dict(mod.SERVICES, {"drive": (base, *mod.SERVICES["drive"][1:])})): p.start(); self.addCleanup(p.stop)

    def enroll(self, name, value):
        f = self.conf / (name + ".json"); f.write_text(json.dumps(value)); f.chmod(0o600)

    def snapshot(self, service="drive", **kw):
        out = self.root / ("out%d" % len(os.listdir(self.root))); a = dict(service=service, action="snapshot", path="/dav/spaces/" + SPACE + "/a.md", output=out, input=None, backup=None, expected_etag=None, expected_id=None, dry_run=False, max_bytes=None, accept_nonatomic_create=False, accept_nonatomic_delete=False); a.update(kw)
        with redirect_stdout(io.StringIO()) as said: mod.transfer(SimpleNamespace(**a))
        return out.read_bytes(), said.getvalue()

    def test_signs_in_once_and_reads_the_opened_space(self):
        body, said = self.snapshot(); self.assertEqual(body, b"rule"); self.assertNotIn("t" * 32, said); self.assertNotIn(SECRET, said)
        posts = [x for x in self.s.seen if x[0] == "POST"]; self.assertEqual(len(posts), 1); self.assertEqual(posts[0][2], "Bearer none")
        form = dict(urllib.parse.parse_qsl(posts[0][3].decode())); self.assertEqual((form["grant_type"], form["scope"], form["client_id"]), ("client_credentials", "openid", "drive-programs"))
        head, says = (json.loads(base64.urlsafe_b64decode(p + "==")) for p in form["client_assertion"].split(".")[:2])
        self.assertEqual((says["iss"], says["sub"], says["aud"]), ("drive-programs", "drive-programs", mod.IDENTITY)); self.assertTrue(0 < says["exp"] - time.time() <= 60); self.assertEqual(head["alg"], "ES256")
        # The key goes to nobody, and the token is not kept.
        self.assertTrue(all(SECRET not in str(x) and "PRIVATE" not in str(x) and x[2].startswith("Bearer ") for x in self.s.seen if x[0] != "POST")); self.assertNotIn("_token", (self.conf / "drive.json").read_text())

    def test_refuses_more_or_less_than_the_one_space(self):
        for drives in ({"value": []}, {"value": [OWN]}, {"value": [OWN, GIVEN, drive("storage$person", "person")]}, {"value": [OWN, drive("storage$person", "person")]}, {"value": [OWN, GIVEN, drive("storage$team", "x", "project")]}, {"value": [drive(SPACE, "program")]}, {"value": [{}]}, []):
            self.s.drives = drives
            with self.assertRaises(SystemExit): self.snapshot()
        self.assertFalse(any("/dav/" in x[1] for x in self.s.seen))

    def test_waits_while_drive_still_works_on_an_upload(self):
        with patch.object(mod, "PROCESSING_PAUSE", 0):
            self.s.busy = 3; self.assertEqual(self.snapshot()[0], b"rule"); self.assertEqual(len([x for x in self.s.seen if x[1].endswith("/a.md")]), 4)
            self.s.busy = 99
            with self.assertRaises(SystemExit): self.snapshot()
            # A change is never sent again.
            self.s.busy = 0; seen = len(self.s.seen)
            with patch.object(Server, "do_PUT", lambda s: (s.server.seen.append(("PUT", s.path, "Bearer x", b"")), s.rfile.read(int(s.headers["Content-Length"])), s.answer(425))), self.assertRaises(SystemExit):
                mod.dav_exchange("PUT", "/dav/spaces/" + SPACE + "/a.md", {**mod.store_credential("drive")}, b"x")
            self.assertEqual([x[0] for x in self.s.seen[seen:] if x[0] == "PUT"], ["PUT"])

    def test_the_signature_is_right_and_each_proof_is_new(self):
        public = self.root / "public.pem"; subprocess.run(["/usr/bin/openssl", "pkey", "-pubout", "-out", public], input=SECRET.encode(), check=True, stderr=subprocess.DEVNULL); seen = set()
        for n in range(40):  # Numbers with a leading zero, or with one byte more, come up by chance.
            text, sig = mod.proof("drive-programs", SECRET).rsplit(".", 1); raw = base64.urlsafe_b64decode(sig + "=="); self.assertEqual(len(raw), 64); seen.add(text)
            number = lambda b: (lambda v: b"\x02" + bytes([len(v)]) + v)((b"\0" if b.lstrip(b"\0")[:1] >= b"\x80" else b"") + b.lstrip(b"\0")); both = number(raw[:32]) + number(raw[32:])
            f = self.root / "sig"; f.write_bytes(b"0" + bytes([len(both)]) + both)
            self.assertEqual(subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", public, "-signature", f], input=text.encode(), capture_output=True).returncode, 0)
        self.assertEqual(len(seen), 40)
        other = subprocess.run(["/usr/bin/openssl", "genpkey", "-algorithm", "ed25519"], capture_output=True, text=True, check=True).stdout
        for bad in (other, SECRET.replace("M", "N", 1), "-----BEGIN PRIVATE KEY-----\n" + "A" * 60 + "\n-----END PRIVATE KEY-----\n"):
            with self.assertRaises(SystemExit) as e: mod.proof("drive-programs", bad)
            self.assertNotIn("PRIVATE", str(e.exception))

    def test_refused_or_strange_sign_in_stops_everything(self):
        for token in ((401, {}), (200, {}), (200, {"access_token": "short", "token_type": "Bearer"}), (200, {"access_token": "t" * 32, "token_type": "mac"}), (200, {"access_token": "t" * 32, "token_type": "Bearer", "refresh_token": "x"})):
            self.s.token = token
            with self.assertRaises(SystemExit) as e: self.snapshot()
            self.assertNotIn(SECRET, str(e.exception))
        self.assertTrue(all(x[0] == "POST" for x in self.s.seen))
        for bad in ({"client_id": "a b", "secret": SECRET}, {"client_id": "a", "secret": "short"}, {"secret": SECRET}):
            self.enroll("drive", bad)
            with self.assertRaises(SystemExit): self.snapshot()

    def test_the_old_name_leads_to_drive_only_after_the_move(self):
        self.enroll("opencloud", {"username": "x", "secret": "y"}); self.assertEqual(mod.store_of("opencloud"), "opencloud"); self.assertEqual(mod.store_of("drive"), "drive")
        mark = self.conf / "opencloud-moved-to-drive"; mark.touch(mode=0o644); mark.chmod(0o644)
        with self.assertRaises(SystemExit): mod.store_of("opencloud")
        mark.chmod(0o600); old = "/dav/spaces/" + SPACE + "/GoreeCloud"; self.assertEqual(self.snapshot("opencloud", path=old + "/a.md")[0], b"rule")
        self.assertEqual(mod.scoped_directory(old, "drive", True)[1], "/dav/spaces/" + SPACE)
        # An old path with the new name, or a new path with the old name, is a mistake and not a guess.
        for service, path in (("drive", old + "/a.md"), ("opencloud", "/dav/spaces/" + SPACE + "/a.md"), ("opencloud", old + "/GoreeCloud/a.md"), ("opencloud", old + "/../a.md"), ("drive", "/dav/spaces/" + SPACE)):
            with self.assertRaises(SystemExit): self.snapshot(service, path=path)
        mark.unlink(); mark.symlink_to(self.conf / "drive.json")
        with self.assertRaises(SystemExit): mod.store_of("opencloud")

    def main(self, *argv):
        with patch.object(mod.sys, "argv", ["gc-services", *argv]), redirect_stdout(io.StringIO()) as said: mod.main()
        return said.getvalue()

    def test_the_old_name_lists_the_one_store_after_the_move(self):
        mark = self.conf / "opencloud-moved-to-drive"; mark.touch(mode=0o600); mark.chmod(0o600); out = self.root / "drives"; ask = ("api", "opencloud", "GET", "/graph/v1.0/me/drives", "--output")
        self.root.chmod(0o700); said = self.main(*ask, str(out)); self.assertEqual(json.loads(out.read_bytes()), {"value": [{"id": SPACE, "driveType": "personal"}]}); self.assertNotIn("t" * 32, said)
        self.assertIn("succeeded", self.main("auth-check", "opencloud"))
        seen = len(self.s.seen)
        for wrong in ((*ask, str(out)), ("api", "opencloud", "GET", "/graph/v1.0/users", "--output", str(self.root / "u")), ("api", "opencloud", "DELETE", "/graph/v1.0/me/drives", "--confirm-write", "--confirm-delete"), ("api", "opencloud", "GET", "/graph/v1.0/me/drives")):
            with self.assertRaises(SystemExit): self.main(*wrong)
        self.assertEqual(len(self.s.seen), seen)
        for drives in ([OWN, SHARES], [OWN, GIVEN, drive("storage$other", "somebody")]):
            self.s.drives = {"value": drives}
            with self.assertRaises(SystemExit): self.main(*ask, str(self.root / "more"))
        self.assertFalse((self.root / "more").exists())

    def test_replaces_with_a_backup(self):
        new = self.root / "new"; new.write_bytes(b"better"); back = self.root / "back"
        with self.assertRaises(SystemExit):  # The revision after the change has to be read back; this server keeps "r1".
            mod.transfer(SimpleNamespace(service="drive", action="replace", path="/dav/spaces/" + SPACE + "/a.md", output=None, input=new, backup=back, expected_etag='"r1"', expected_id=SPACE + "!file", dry_run=False, confirm_write=True, max_bytes=None))
        self.assertEqual((back.read_bytes(), self.s.file), (b"rule", b"better"))


if __name__ == "__main__": unittest.main()
