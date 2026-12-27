#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests with a stand-in client and made-up feeds. Nothing reaches the network."""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import pathlib
import stat
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("watch", HERE / "gc-competitor-watch.py")
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)

CLIENT = '''#!%s -B
import hashlib, json, pathlib, sys
a = sys.argv[1:]; root = pathlib.Path(%r)
o = {a[i]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
if a[0] == "api":
    pathlib.Path(o["--output"]).write_text(json.dumps({"value": [{"driveType": "personal", "id": "s"}]})); sys.exit()
assert "drive" in a[:2]
p = root / "docs" / o["--path"].removeprefix("/dav/spaces/s/")
tag = lambda: hashlib.sha256(p.read_bytes()).hexdigest()
if a[2] == "list":
    pathlib.Path(o["--output"]).write_text(json.dumps({"entries": [{"name": x.name, "type": "folder" if x.is_dir() else "file"} for x in p.iterdir()]}))
elif a[2] == "snapshot":
    pathlib.Path(o["--output"]).write_bytes(p.read_bytes()); print(json.dumps({"etag": tag(), "file_id": "f", "sha256": tag()}))
elif a[2] == "mkdir":
    p.mkdir()
elif a[2] == "upload":
    assert not p.exists() and "--confirm-write" in a and "--accept-nonatomic-create" in a
    p.write_bytes(pathlib.Path(o["--input"]).read_bytes())
elif a[2] == "replace":
    assert o["--expected-etag"] == tag() and "--confirm-write" in a
    pathlib.Path(o["--backup"]).write_bytes(p.read_bytes()); p.write_bytes(pathlib.Path(o["--input"]).read_bytes())
'''


def atom(*numbers, extra=""):
    items = "".join(f'<entry><id>r{n}</id><title>v{n}</title><updated>2026-12-{n:02}T00:00:00Z</updated>'
                    f'<link rel="alternate" href="https://github.com/a/b/releases/tag/v{n}"/>'
                    f'<content type="html">&lt;p&gt;Adds | thing {n}&lt;/p&gt;&lt;script&gt;bad()&lt;/script&gt;</content></entry>' for n in numbers)
    return f'{extra}<feed xmlns="http://www.w3.org/2005/Atom">{items}</feed>'.encode()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = pathlib.Path(self.dir.name)
        (self.home / "docs/Projects/Vault").mkdir(parents=True)
        client = self.home / "client"
        client.write_text(CLIENT % (sys.executable, str(self.home)))
        client.chmod(0o700)
        self.settings = {"client": str(client), "projects": "Projects", "state": str(self.home / "state"),
                         "products": {"Vault": {"Rival": "github:a/b"}, "Notes": {"Rival": "github:a/b", "Shop": "appstore:123456789"}}}
        self.answers = {"https://github.com/a/b/releases.atom": atom(3, 2, 1),
                        "https://itunes.apple.com/lookup?country=us&id=123456789": json.dumps({"results": [{"version": "5.0", "trackViewUrl": "https://apps.apple.com/us/app/x/id1?uo=4", "releaseNotes": "Faster"}]}).encode()}

    def config(self):
        path = self.home / "settings.json"
        path.write_text(json.dumps(self.settings))
        path.chmod(0o600)
        return w.Config(path)

    def get(self, url, etag):
        a = self.answers[url]
        if isinstance(a, Exception):
            raise a
        return a, "tag"

    def quiet(self, f, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = f(*args)
        return code, out.getvalue()

    def checked(self):
        c = self.config()
        s = w.State(c.state)
        self.addCleanup(s.lock.close)
        return c, s, self.quiet(w.check, c, s, self.get, 0)


class Checks(Base):
    def test_first_look_keeps_one_and_later_only_new(self):
        c, s, (code, out) = self.checked()
        self.assertEqual(code, 0)
        self.assertIn("2 of 2 products were checked in the last day. 2 releases wait", out)
        self.answers["https://github.com/a/b/releases.atom"] = atom(5, 4, 3, 2, 1)
        self.quiet(w.check, c, s, self.get, 0)
        self.assertEqual([e["title"] for e in s.data["sources"]["github:a/b"]["new"]], ["v5", "v4", "v3"])
        self.quiet(w.check, c, s, self.get, 0)
        self.assertEqual(len(s.data["sources"]["github:a/b"]["new"]), 3)

    def test_unchanged_answer_counts_as_checked(self):
        c, s, _ = self.checked()
        s.data["sources"]["github:a/b"]["ok"] = "2026-01-01T00:00:00+00:00"
        code, _ = self.quiet(w.check, c, s, lambda u, t: (None, t), 0)
        self.assertEqual(code, 0)

    def test_a_failure_is_reported_and_keeps_the_last_good_time(self):
        c, s, _ = self.checked()
        old = (w.now() - datetime.timedelta(hours=30)).isoformat()
        s.data["sources"]["github:a/b"]["ok"] = old
        self.answers["https://github.com/a/b/releases.atom"] = w.Failed("HTTP 404")
        code, out = self.quiet(w.check, c, s, self.get, 0)
        self.assertEqual(code, 1)
        self.assertIn("Not checked in the last day: Vault", out)
        self.assertNotIn("last day: Notes", out)
        self.assertIn(f"HTTP 404. Last good answer: {old}", out)

    def test_bad_answers_do_not_stop_the_others(self):
        for bad in (b"<html>", b"not xml", atom(1, extra='<!DOCTYPE x [<!ENTITY a "b">]>'), b"<html></html>", atom()):
            self.answers["https://github.com/a/b/releases.atom"] = bad
            c, s, (code, out) = self.checked()
            self.assertEqual(code, 1, bad)
            self.assertTrue(s.data["sources"]["appstore:123456789"]["ok"])
            s.lock.close()

    def test_a_project_without_competitors_is_named(self):
        c, s, _ = self.checked()
        code, out = self.quiet(w.status, c, s, {"Vault", "Browser"})
        self.assertEqual(code, 1)
        self.assertIn("No competitors are named for: Browser", out)

    def test_never_checked_is_not_a_pass(self):
        c = self.config()
        s = w.State(c.state)
        self.addCleanup(s.lock.close)
        self.assertEqual(self.quiet(w.status, c, s, None)[0], 1)

    def test_two_runs_cannot_overlap(self):
        c, s, _ = self.checked()
        with self.assertRaises(w.Failed):
            w.State(c.state)


class News(Base):
    def test_list_then_reviewed(self):
        c, s, _ = self.checked()
        _, out = self.quiet(w.news, c, s)
        self.assertIn("[Vault, Notes] Rival", out)
        self.assertIn("Adds / thing 3", out)
        self.assertNotIn("bad()", out)
        self.answers["https://github.com/a/b/releases.atom"] = atom(4, 3, 2, 1)
        self.quiet(w.check, c, s, self.get, 0)
        self.quiet(w.reviewed, s)
        self.assertEqual([e["title"] for e in s.data["sources"]["github:a/b"]["new"]], ["v4"], "a release found after the list stays")

    def test_fetched_text_is_harmless(self):
        self.assertEqual(w.plain("<b>a</b>\x1b[31m\n| b\u202e", 50), "a [31m / b")
        self.assertEqual(w.link("javascript:alert(1)"), "")
        self.assertEqual(w.link("https://a.b/c d"), "")
        self.assertEqual(w.link("https://a.b/c|d"), "")


class Propose(Base):
    URL = "https://github.com/a/b/releases/tag/v3"

    def go(self, c, s, product="Vault", idea="Let people sort items by last use.", url=URL):
        return self.quiet(w.propose, c, s, w.Store(c), product, "Rival", idea, url)

    def test_creates_then_adds_and_keeps_a_copy(self):
        c, s, _ = self.checked()
        self.quiet(w.news, c, s)
        self.quiet(w.reviewed, s)
        self.go(c, s)
        doc = self.home / "docs/Projects/Vault" / w.DOCUMENT
        self.assertIn("rev.1 |", doc.read_text())
        self.go(c, s, idea="Show a warning | before a shared item is removed.")
        text = doc.read_text()
        self.assertIn("rev.2 |", text)
        self.assertEqual(text.count("| Proposed |"), 2)
        self.assertIn("warning / before", text)
        self.go(c, s)
        self.assertEqual(doc.read_text(), text, "the same idea is not added twice")
        copies = list((self.home / "state/backups").iterdir())
        self.assertEqual(len(copies), 1)
        self.assertEqual(stat.S_IMODE(os.stat(copies[0].parent).st_mode), 0o700)

    def test_makes_a_missing_folder(self):
        c, s, _ = self.checked()
        self.go(c, s, product="Notes")
        self.assertTrue((self.home / "docs/Projects/Notes" / w.DOCUMENT).exists())

    def test_refuses_what_it_cannot_back_up(self):
        c, s, _ = self.checked()
        for kwargs in ({"url": "https://github.com/a/b/releases/tag/v99"}, {"url": ""}, {"idea": "Short"}, {"product": "Other"}):
            with self.assertRaises(w.Failed):
                self.go(c, s, **kwargs)
        self.assertEqual(list((self.home / "docs/Projects/Vault").iterdir()), [])

    def test_leaves_an_edited_document_alone(self):
        c, s, _ = self.checked()
        doc = self.home / "docs/Projects/Vault" / w.DOCUMENT
        doc.write_text("# Mine\n\nNo table\n")
        with self.assertRaises(w.Failed):
            self.go(c, s)
        self.assertEqual(doc.read_text(), "# Mine\n\nNo table\n")


class Settings(Base):
    def test_refuses_unusable_settings(self):
        for where in ("github:a", "github:../b", "github:a/..", "feed:http://a.b/c", "feed:https://localhost/", "file:/etc/passwd", "appstore:x"):
            self.settings["products"] = {"Vault": {"Rival": where}}
            with self.assertRaises(w.Failed, msg=where):
                self.config()
        for name in ("../Vault", "", "A/B"):
            self.settings["products"] = {name: {"Rival": "github:a/b"}}
            with self.assertRaises(w.Failed, msg=name):
                self.config()

    def test_refuses_settings_that_others_can_change(self):
        self.config()
        path = self.home / "settings.json"
        path.chmod(0o666)
        with self.assertRaises(w.Failed):
            w.Config(path)

    def test_the_example_is_valid(self):
        copy = self.home / "example.json"
        copy.write_text((HERE / "settings.example.json").read_text())
        copy.chmod(0o600)
        self.assertTrue(w.Config(copy).products)

    def test_a_move_to_another_site_is_refused(self):
        req = w.urllib.request.Request("https://github.com/a/b")
        with self.assertRaises(w.Failed):
            w.SameHost().redirect_request(req, None, 302, "", {}, "https://evil.example/a")


if __name__ == "__main__":
    unittest.main()
