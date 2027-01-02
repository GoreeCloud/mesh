# SPDX-License-Identifier: Apache-2.0
"""Offline tests with a stand-in client and made-up documents. No real document store is used."""
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
PROGRAM = pathlib.Path(__file__).resolve().with_name("gc-start-page.py")
spec = importlib.util.spec_from_file_location("start_page", PROGRAM)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

CONTROL = "| Internal document revision | rev.{} |\n| Last edited | 2026-01-01T00:00:00+00:00 |\n"
RULES = "# Rules\n\n" + CONTROL.format(4) + "\n**Reviews:** self-review is enough.\n\n## 1. Before work\nLook first.\n\n## 2. Safety\nNever guess.\n\n## 3. Code\nTest it.\n\n### 3.1. Style\nKeep it short.\n\n## 4. Servers\nBack up first.\n"
TOOLS = "# Tools\n\n" + CONTROL.format(2) + "\nUse the listed tools.\n\n## Failures\nWrite them down.\n"
INDEX = ("# Index\n\n| Covers | rules |\n\n## By task\n\n| Task | Open |\n| --- | --- |\n| Any task | 1, 2 |\n| Writing code | R, 3, 2 |\n| Changing a server | 4 |\n\n## Codes\n\n"
         "| R | `self-review is enough` | Reviews |\n| 1 | `## 1. Before work` | Start |\n| 2 | `## 2. Safety` | Safety |\n| 3 | `## 3. Code` | Code |\n| 4 | `## 4. Servers` | Servers |\n")
PAGE = ("# Start\n\n| Covers | Revision | SHA-256 begins |\n| --- | --- | --- |\n| `Rules.md` | rev.{} | `{}` |\n| `Tools/README.md` | rev.{} | `{}` |\n\n"
        "Internal document revision: rev.1. External version: 1.0.0. Last edited: 2026-01-01T00:00:00+00:00.\n\nLook first.\n\n| Task | Open these |\n| --- | --- |\n"
        "| Writing code | `SELF-review is enough`; `3. Code` |\n| Server work | `4. Servers` |\n")
FAKE = r'''#!%s
import hashlib, json, pathlib, sys
top = pathlib.Path(%r); files = top / "files"; a = sys.argv[1:]
with open(top / "calls", "a") as f: f.write(json.dumps(a) + "\n")
mode = (top / "mode").read_text()
if mode == "fail": print("secret detail"); print("secret detail", file=sys.stderr); sys.exit(1)
get = lambda k: a[a.index(k) + 1]
if a[0] == "api":
    pathlib.Path(get("--output")).write_text(json.dumps({"value": [{"id": "s1", "driveType": "personal"}, {"id": "s2", "driveType": "project"}]})); sys.exit()
assert "drive" in a[:2]
prefix = "/dav/spaces/s1/"; assert get("--path").startswith(prefix)
path = files / get("--path")[len(prefix):]; data = path.read_bytes()
meta = lambda d: {"etag": '"%%s"' %% hashlib.md5(d).hexdigest(), "file_id": "id-" + path.name, "sha256": hashlib.sha256(d).hexdigest(), "size": len(d)}
if a[2] == "snapshot":
    out = pathlib.Path(get("--output")); assert not out.exists(); out.write_bytes(data + (b"x" if mode == "altered" else b"")); print(json.dumps(meta(data)))
elif a[2] == "replace":
    if "--confirm-write" not in a or get("--expected-etag") != meta(data)["etag"] or get("--expected-id") != meta(data)["file_id"]: sys.exit(3)
    back = pathlib.Path(get("--backup")); assert not back.exists(); back.write_bytes(data)
    path.write_bytes(pathlib.Path(get("--input")).read_bytes())
    if mode == "race": (files / "Rules.md").write_text((files / "Rules.md").read_text() + "\nlater\n")
'''


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = pathlib.Path(temp.name).resolve()
        (self.dir / "files/Tools").mkdir(parents=True)
        self.write("client", FAKE % (sys.executable, str(self.dir))).chmod(0o700)
        self.write("mode", "ok")
        self.write("calls", "")
        for name, text in (("Rules.md", RULES), ("Tools/README.md", TOOLS), ("Index.md", INDEX)):
            self.write("files/" + name, text)
        self.page(PAGE.format(4, self.sha(RULES), 2, self.sha(TOOLS)))
        self.settings = {"client": str(self.dir / "client"), "page": "Start.md", "state": str(self.dir / "state"),
                         "sources": {"Rules.md": ["## 1. Before work", "## 2. Safety"], "Tools/README.md": ["# Tools", "## Failures"]},
                         "index": {"path": "Index.md", "covers": "Rules.md", "every_task": "Any task", "other_names": {"Changing a server": "Server work"}}}

    @staticmethod
    def sha(text):
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        path.chmod(0o600)
        return path

    def text(self, name="Start.md"):
        return (self.dir / "files" / name).read_text()

    def page(self, text):
        self.write("files/Start.md", text)

    def change(self, name, old, new):
        text = self.text(name)
        self.assertEqual(text.count(old), 1, old)
        self.write("files/" + name, text.replace(old, new))

    def do(self, action="check", reviewed=False):
        said = []
        config = m.Config(str(self.write("config.json", json.dumps(self.settings))))
        code = m.run(config, m.Store(config), action, reviewed, said.append)
        return code, said

    def writes(self):
        return [c for c in map(json.loads, (self.dir / "calls").read_text().splitlines()) if "replace" in c]

    def accept(self):
        self.assertEqual(self.do("update", True), (0, ["The page is up to date"]))


class Reviewing(Base):
    def test_nothing_is_trusted_before_the_first_review(self):
        code, said = self.do("update")
        self.assertEqual((code, len(said), self.writes()), (1, 5, []))
        self.assertIn("Compare this with the page: Rules.md: ## 2. Safety", said)
        self.accept()
        self.assertEqual(self.do(), (0, ["The page is up to date"]))

    def test_a_change_elsewhere_updates_only_the_checksums(self):
        self.accept()
        self.change("Rules.md", "Back up first.", "Back up first, then test.")
        self.change("Rules.md", "rev.4", "rev.5")
        before = self.text()
        self.assertEqual(self.do(), (1, ["Out of date: Rules.md is at rev.5, and the page covers rev.4"]))
        self.assertEqual((self.text(), self.writes()), (before, []))
        self.assertEqual(self.do("update"), (0, ["Out of date: Rules.md is at rev.5, and the page covers rev.4", "The page was updated"]))
        after = self.text()
        self.assertIn(f"| `Rules.md` | rev.5 | `{self.sha(self.text('Rules.md'))}` |", after)
        self.assertRegex(after, r"Internal document revision: rev\.2\. External version: 1\.0\.0\. Last edited: 20\d\d-")
        changed = [a for a, b in zip(before.split("\n"), after.split("\n"), strict=True) if a != b]
        self.assertEqual(len(changed), 2)
        self.assertEqual([p.read_text() for p in (self.dir / "state").glob("page-*.md")], [before])
        self.assertEqual(self.do("update"), (0, ["The page is up to date"]))
        self.assertEqual(len(self.writes()), 1)

    def test_a_changed_rule_needs_a_reader(self):
        self.accept()
        self.change("Rules.md", "Never guess.", "Never guess, and never rush.")
        for action in ("check", "update"):
            code, said = self.do(action)
            self.assertEqual((code, said[0], len(said)), (1, "Compare this with the page: Rules.md: ## 2. Safety", 2))
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.do("update", True)[0], 0)
        self.assertEqual(self.do()[0], 0)

    def test_a_new_revision_line_alone_is_not_a_changed_rule(self):
        self.accept()
        self.change("Tools/README.md", "rev.2", "rev.3")
        self.assertEqual(self.do("update")[0], 0)

    def test_a_change_without_a_new_revision_is_noticed(self):
        self.accept()
        self.change("Rules.md", "Test it.", "Test it twice.")
        self.assertEqual(self.do(), (1, ["Out of date: Rules.md changed without a new revision number"]))

    def test_only_ten_copies_are_kept(self):
        self.accept()
        for i in range(12):
            self.change("Rules.md", f"rev.{4 + i}", f"rev.{5 + i}")
            self.assertEqual(self.do("update")[0], 0)
        self.assertEqual(len(list((self.dir / "state").glob("page-*.md"))), 10)


class Correcting(Base):
    def broken(self, want):
        for reviewed in (False, True):
            code, said = self.do("update", reviewed)
            self.assertEqual((code, self.writes()), (1, []))
            self.assertIn("Correct this: " + want, said)

    def test_a_phrase_that_leads_nowhere_or_to_two_places(self):
        self.change("Rules.md", "## 4. Servers", "## 4. Machines")
        self.broken("Server work: `4. Servers` does not lead to one place")
        self.change("Rules.md", "## 4. Machines", "## 4. Servers\nsee 4. servers")
        self.broken("Server work: `4. Servers` does not lead to one place")

    def test_an_every_task_section_that_moved(self):
        self.change("Rules.md", "## 2. Safety", "## 2. Care")
        self.broken("`## 2. Safety` does not lead to one place in Rules.md")

    def test_the_index_lists_more_than_the_page(self):
        self.change("Index.md", "| Changing a server | 4 |", "| Changing a server | 4, 3 |\n| Writing a letter | R |")
        self.broken("Server work: the index also lists 3, `## 3. Code`")
        self.broken("the index lists the task “Writing a letter”, and the page does not")

    def test_the_index_has_no_tasks(self):
        self.change("Index.md", "| Any task | 1, 2 |\n", "")
        self.broken("the index has no table of tasks")

    def test_a_page_that_does_not_fit_or_lost_a_part(self):
        good = self.text()
        self.page(good + "x" * m.LIMIT)
        self.broken(f"the page has {len(good) + m.LIMIT} characters, and more than {m.LIMIT} do not fit in one call")
        self.page(good.replace("Last edited", "Edited"))
        self.broken("the page needs one line with its revision and last edit")
        self.page(good.replace("| `Tools/README.md` |", "| `Other.md` |"))
        self.broken("the page does not list exactly the files that it covers")
        self.page(good + "\n# Start\n")
        self.broken("the page needs one title that occurs nowhere else in it")
        self.page(good.split("| Task |")[0])
        self.broken("the page has no table of tasks")


class SeparateTasks(Base):
    """The table of tasks is on a page of its own."""

    def setUp(self):
        super().setUp()
        top, table = self.text().split("| Task |")
        self.page(top + "Find your task in `Tools/Tasks.md`.\n")
        self.tasks = "# Tasks\n\nInternal document revision: rev.1. External version: 1.0.0. Last edited: 2026-01-01T00:00:00+00:00.\n\n| Task |" + table
        self.write("files/Tools/Tasks.md", self.tasks)
        self.settings["tasks"] = "Tools/Tasks.md"

    broken = Correcting.broken

    def test_only_the_start_page_is_written(self):
        self.accept()
        self.change("Rules.md", "rev.4", "rev.5")
        self.assertEqual(self.do("update")[0], 0)
        self.assertEqual((self.do()[0], self.text("Tools/Tasks.md"), len(self.writes())), (0, self.tasks, 1))

    def test_its_phrases_and_tasks_are_checked(self):
        self.change("Rules.md", "## 4. Servers", "## 4. Machines")
        self.broken("Server work: `4. Servers` does not lead to one place")
        self.change("Rules.md", "## 4. Machines", "## 4. Servers")
        self.change("Index.md", "| Changing a server | 4 |", "| Changing a server | 4, 3 |\n| Writing a letter | R |")
        self.broken("Server work: the index also lists 3, `## 3. Code`")
        self.broken("the index lists the task “Writing a letter”, and the page does not")

    def test_it_has_to_fit_and_be_whole(self):
        self.write("files/Tools/Tasks.md", self.tasks + "x" * m.LIMIT)
        self.broken(f"the page of tasks has {len(self.tasks) + m.LIMIT} characters, and more than {m.LIMIT} do not fit in one call")
        self.write("files/Tools/Tasks.md", self.tasks.replace("Last edited", "Edited"))
        self.broken("the page of tasks needs one line with its revision and last edit")
        self.write("files/Tools/Tasks.md", self.tasks + "\n# Tasks\n")
        self.broken("the page of tasks needs one title that occurs nowhere else in it")
        self.write("files/Tools/Tasks.md", self.tasks.split("| Task |")[0])
        self.broken("the page of tasks has no table")

    def test_the_start_page_names_it_and_has_no_second_table(self):
        good = self.text()
        self.page(good.replace("`Tools/Tasks.md`", "another page"))
        self.broken("the page does not name the page of tasks")
        self.page(good + "\n| Writing code | `3. Code` |\n")
        self.broken("the page has a second table of tasks")

    def test_a_missing_page_or_a_bad_path(self):
        (self.dir / "files/Tools/Tasks.md").unlink()
        with self.assertRaises(m.Failed):
            self.do("update", True)
        for bad in ("../x.md", "Start.md", "Rules.md", "", None):
            self.settings["tasks"] = bad
            with self.assertRaises(m.Failed):
                self.do("update", True)


class Failing(Base):
    def failed(self, want=None):
        with self.assertRaises(m.Failed) as e:
            self.do("update", True)
        self.assertNotIn("secret", str(e.exception))
        self.assertIn(want or "", str(e.exception))

    def test_the_client_fails_or_a_file_changes_while_it_is_read(self):
        for mode, want in (("fail", "reported an error"), ("altered", "changed while it was read")):
            self.write("mode", mode)
            self.failed(want)
        self.assertFalse((self.dir / "state/reviewed.json").exists())

    def test_a_missing_file_or_revision(self):
        self.change("Rules.md", "| Internal document revision | rev.4 |\n", "")
        self.failed("no single revision number")
        (self.dir / "files/Rules.md").unlink()
        self.failed("reported an error")

    def test_a_file_that_changes_during_the_update_is_not_marked_as_reviewed(self):
        self.accept()
        self.change("Rules.md", "rev.4", "rev.5")
        self.write("mode", "race")
        code, said = self.do("update")
        self.assertEqual((code, said[-1]), (1, "The page was saved, but a file changed at the same moment. Run this again"))

    def test_someone_else_changed_the_page_first(self):
        self.accept()
        self.change("Rules.md", "rev.4", "rev.5")
        config = m.Config(str(self.dir / "config.json"))
        store = m.Store(config)
        page = m.Page(config, store)
        self.page(self.text() + "A newer line.\n")
        with self.assertRaises(m.Failed):
            store.replace("Start.md", page.refreshed(), page.meta, self.dir / "copy")
        self.assertIn("A newer line.", self.text())

    def test_unsafe_state_and_settings(self):
        self.accept()
        (self.dir / "state/reviewed.json").write_text("{")
        self.failed("damaged")
        (self.dir / "state").chmod(0o750)
        self.failed("private to you")
        (self.dir / "state").chmod(0o700)
        base = json.dumps(self.settings)
        for change in (lambda d: d.pop("page"), lambda d: d.update(extra=1), lambda d: d.update(client="client"), lambda d: d.update(page="../x.md"),
                       lambda d: d.update(page="Rules.md"), lambda d: d["sources"].update({"Rules.md": []}), lambda d: d["index"].update(covers="Other.md")):
            self.settings = json.loads(base)
            change(self.settings)
            self.failed()
        self.settings = json.loads(base)
        path = self.write("config.json", base)
        path.chmod(0o620)
        with self.assertRaises(m.Failed):
            m.Config(str(path))

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_as_a_program(self):
        path = self.write("config.json", json.dumps(self.settings))
        call = lambda *a: subprocess.run([sys.executable, "-B", str(PROGRAM), "--config", str(path), *a], capture_output=True, text=True, timeout=60)
        self.assertEqual(call("check").returncode, 1)
        self.assertEqual(call("update", "--reviewed").returncode, 0)
        r = call("check")
        self.assertEqual((r.returncode, r.stdout), (0, "The page is up to date\n"))
        self.assertEqual(call("check", "--reviewed").returncode, 2)
        self.write("mode", "fail")
        r = call("check")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", "Could not check: the document client reported an error\n"))


if __name__ == "__main__":
    unittest.main()
