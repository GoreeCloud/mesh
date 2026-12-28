# SPDX-License-Identifier: Apache-2.0
"""Offline tests with a disposable stand-in store. No credentials, network or real OpenCloud."""
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import opencloud_mcp as m  # noqa: E402
import opencloud_records_mcp as w  # noqa: E402
from test_opencloud_mcp import check_schema, request  # noqa: E402

FAKE = r'''#!%s
import hashlib, json, pathlib, sys
state = pathlib.Path(%r)
args = sys.argv[1:]
mode = (state / "mode").read_text()
with open(state / "calls", "a") as f:
    f.write(json.dumps(args) + "\n")
def arg(name): return args[args.index(name) + 1]
def tag(data): return '"' + hashlib.sha256(data).hexdigest()[:16] + '"'
if args[:3] == ["api", "opencloud", "GET"]:
    pathlib.Path(arg("--output")).write_text(json.dumps({"value": [{"id": "space-1", "driveType": "personal"}]})); sys.exit()
prefix = {"opencloud": "/dav/spaces/space-1/Root/", "drive": "/dav/spaces/m$space-1/"}[args[1]]
assert arg("--path").startswith(prefix)
file = state / "store" / "Root" / arg("--path")[len(prefix):]
if args[2] == "list":
    rows = [{"name": p.name, "type": "folder" if p.is_dir() else "file"} for p in sorted(file.iterdir())]
    pathlib.Path(arg("--output")).write_text(json.dumps({"entries": rows, "depth": 1, "count": len(rows)}))
elif args[2] == "snapshot":
    data = file.read_bytes()
    pathlib.Path(arg("--output")).write_bytes(data)
    print(json.dumps({"etag": tag(data), "file_id": "space-1!f", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}))
elif args[2] in ("replace", "upload"):
    assert "--confirm-write" in args
    if mode == "raced": file.write_bytes(b"someone else\n")
    if args[2] == "replace":
        old = file.read_bytes()
        if tag(old) != arg("--expected-etag"): sys.exit(1)
        pathlib.Path(arg("--backup")).write_bytes(old)
    else:
        assert "--accept-nonatomic-create" in args
        if file.exists(): sys.exit(1)
    if mode != "lost": file.write_bytes(pathlib.Path(arg("--input")).read_bytes())
    if mode == "unsure": sys.exit(1)
else:
    sys.exit(3)
'''


class Records(unittest.TestCase):
    where = ("Root", None)
    tools = (w.TOOLS, w.SERVER)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = pathlib.Path(temp.name).resolve()
        self.program = self.state / "client"
        self.program.write_text(FAKE % (sys.executable, str(self.state)))
        self.program.chmod(0o700)
        self.store = self.state / "store" / "Root"
        (self.store / "Tasks" / "Mesh").mkdir(parents=True)
        self.file = self.store / "Tasks" / "Mesh" / "a.md"
        self.file.write_text("# A 🌱\none\ntwo\ntwo\n", encoding="utf-8")
        (self.store / "Rules.md").write_text("rules\n")
        (self.store / "Tasks" / "data.json").write_text("{}")
        self.backups = self.state / "backups"
        self.backups.mkdir(mode=0o700)
        (self.state / "calls").touch()
        self.mode("ok")
        self.server = w.Server(w.Records(m.Client(self.program), self.where[0], ["Tasks"], self.backups, self.where[1]), *self.tools)

    def mode(self, name):
        (self.state / "mode").write_text(name)

    def sent(self):
        """The writes that reached the client."""
        return [c for c in map(json.loads, (self.state / "calls").read_text().splitlines()) if c[2] in ("replace", "upload", "delete", "mkdir")]

    def call(self, tool, **args):
        req = request("tools/call", name=tool, arguments=args)
        reply = self.server.handle(req)
        check_schema(req, reply)
        out = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(reply["result"]["isError"], out["status"] != "saved")
        return out

    def edit(self, *pairs, path="Tasks/Mesh/a.md", sha=None):
        return self.call("record_edit", path=path, sha256=sha or hashlib.sha256(self.file.read_bytes()).hexdigest(),
                         edits=[{"old": a, "new": b} for a, b in pairs])

    def refused(self, out, part=""):
        self.assertEqual((out["status"], out["changed"]), ("refused", False), out)
        self.assertIn(part, out["reason"])

    def test_tools_say_that_they_change_things(self):
        req = request("tools/list")
        reply = self.server.handle(req)
        check_schema(req, reply)
        tools = {t["name"]: t["annotations"] for t in reply["result"]["tools"]}
        self.assertEqual(sorted(tools), ["record_create", "record_edit"])
        self.assertTrue(all(a["readOnlyHint"] is False for a in tools.values()))
        self.assertTrue(tools["record_edit"]["destructiveHint"])

    def test_edit(self):
        before = self.file.read_bytes()
        out = self.edit(("one", "1 é"), ("1 é\ntwo", "1 é\n2"))
        self.assertEqual((out["status"], out["changed"]), ("saved", True))
        self.assertEqual(self.file.read_text(encoding="utf-8"), "# A 🌱\n1 é\n2\ntwo\n")
        self.assertEqual(out["sha256"], hashlib.sha256(self.file.read_bytes()).hexdigest())
        self.assertEqual((self.backups / out["backup"] / "original").read_bytes(), before)
        self.assertEqual((self.backups / out["backup"] / "path").read_text(), "Tasks/Mesh/a.md\n")

    def test_edit_refusals_send_nothing(self):
        self.refused(self.edit(("two", "2")), "2 times")
        self.refused(self.edit(("three", "3")), "0 times")
        self.refused(self.edit(("one", "one")), "change nothing")
        self.refused(self.edit(("", "x")), "not valid")
        self.refused(self.edit(), "not valid")
        self.refused(self.edit(("one", "1"), sha="0" * 64), "changed since")
        self.refused(self.edit(("one", "1"), sha="x"), "not valid")
        self.refused(self.edit(("one", "a\x1b[31m")), "control")
        self.refused(self.edit(("# A 🌱\none\ntwo\ntwo\n", "")), "empty")
        self.refused(self.edit(("one", "ghp_" + "a" * 36)), "key or token")
        self.refused(self.edit(("one", "-----BEGIN OPENSSH PRIVATE KEY-----")), "key or token")
        self.assertEqual(self.sent(), [])
        self.assertEqual(list(self.backups.iterdir()), [])

    def test_paths_outside_are_refused(self):
        for path in ("Rules.md", "Tasks", "Tasks/data.json", "Tasks/../Rules.md", "/Tasks/a.md", "Tasks//a.md", "Tasks/%2e%2e/Rules.md", "tasks/a.md", "Other/a.md", "", "Tasks/a.md\n"):
            self.refused(self.call("record_create", path=path, text="x\n"))
            self.refused(self.edit(("one", "1"), path=path))
        self.refused(self.call("record_create", path="Tasks/b.md"))
        self.refused(self.call("record_create", path="Tasks/b.md", text=3))
        self.refused(self.call("record_create", path="Tasks/b.md", text="x", force=True))
        self.assertEqual((self.state / "calls").read_text(), "")

    def test_create(self):
        out = self.call("record_create", path="Tasks/Mesh/b.md", text="# B 🌱\n")
        self.assertEqual(out["status"], "saved")
        self.assertEqual((self.store / "Tasks/Mesh/b.md").read_text(encoding="utf-8"), "# B 🌱\n")

    def test_create_refusals_send_nothing(self):
        for name in ("a.md", "A.md"):
            self.refused(self.call("record_create", path="Tasks/Mesh/" + name, text="x\n"), "exists")
        self.refused(self.call("record_create", path="Tasks/None/a.md", text="x\n"))
        self.refused(self.call("record_create", path="Tasks/Mesh/b.md", text=""), "empty")
        self.refused(self.call("record_create", path="Tasks/Mesh/b.md", text="github_pat_" + "a" * 40), "key or token")
        self.assertEqual(self.sent(), [])

    def test_someone_else_is_never_overwritten(self):
        self.mode("raced")
        out = self.edit(("one", "1"))
        self.assertEqual((out["status"], out["changed"]), ("unknown", None))
        self.assertEqual(self.file.read_bytes(), b"someone else\n")
        out = self.call("record_create", path="Tasks/Mesh/b.md", text="mine\n")
        self.assertEqual(out["status"], "unknown")
        self.assertEqual((self.store / "Tasks/Mesh/b.md").read_bytes(), b"someone else\n")

    def test_uncertain_results_say_so(self):
        for mode in ("unsure", "lost"):
            self.mode(mode)
            out = self.edit(("one" if mode == "unsure" else "uno", "uno" if mode == "unsure" else "1"))
            self.assertEqual((out["status"], out["changed"]), ("unknown", None), mode)

    def test_backup_folder_must_be_private(self):
        self.backups.chmod(0o755)
        with self.assertRaises(m.Refused):
            w.Records(m.Client(self.program), "Root", ["Tasks"], self.backups)

    def test_program(self):
        command = [sys.executable, "-B", str(HERE / "opencloud_records_mcp.py"), "--client", str(self.program), *(["--space", self.where[1]] if self.where[1] else ["--root", self.where[0]]), "--write-tree", "Tasks", "--backups", str(self.backups)]
        line = json.dumps(request("tools/call", name="record_create", arguments={"path": "Tasks/c.md", "text": "c\n"})) + "\n"
        # Input stays open until the answer arrives, because closing it cancels the work.
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            p.stdin.write(line.encode())
            p.stdin.flush()
            reply = json.loads(p.stdout.readline())
            p.stdin.close()
            self.assertEqual(p.wait(20), 0)
        self.assertFalse(reply["result"]["isError"])
        self.assertEqual((self.store / "Tasks/c.md").read_text(), "c\n")
        self.assertNotEqual(subprocess.run(command[:-4] + ["--write-tree", "../x", "--backups", str(self.backups)], capture_output=True, check=False).returncode, 0)


class DriveRecords(Records):
    """Every rule above, for one whole GoreeCloud Drive named by its ID."""
    where = (None, "m$space-1")
    tools = (m.named_drive(w.TOOLS), w.DRIVE)

    def test_only_drive_is_asked(self):
        self.assertNotIn("opencloud", json.dumps(self.server.handle(request("tools/list"))).lower())
        self.edit(("one", "1"))
        calls = [json.loads(line) for line in (self.state / "calls").read_text().splitlines()]
        self.assertTrue(calls and all(c[:2] == ["transfer", "drive"] for c in calls), calls)


if __name__ == "__main__":
    unittest.main()
