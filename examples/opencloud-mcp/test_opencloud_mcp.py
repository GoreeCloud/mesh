# SPDX-License-Identifier: Apache-2.0
"""Offline tests with a disposable stand-in client. No credentials, network or real OpenCloud.

Set MCP_SCHEMA to the official 2026-07-28 schema.json to also validate every message (needs jsonschema).
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import opencloud_mcp as m  # noqa: E402

TEXT = "A🌱 café\n" * 5000
FAKE = r'''#!%s
import hashlib, json, os, pathlib, sys, time
state = pathlib.Path(%r)
args = sys.argv[1:]
with open(state / "calls", "a") as f:
    f.write(json.dumps(args) + "\n")
mode = (state / "mode").read_text()
out = pathlib.Path(args[args.index("--output") + 1])
if mode == "hang":
    (state / "pid").write_text(str(os.getpid()))
    time.sleep(60)
if mode == "fail":
    print("secret detail"); print("secret detail", file=sys.stderr); sys.exit(1)
if args[:3] == ["api", "opencloud", "GET"]:
    drives = [{"id": "space-1", "driveType": "personal"}, {"id": "other", "driveType": "project"}]
    if mode == "two": drives[1]["driveType"] = "personal"
    out.write_text(json.dumps({"value": drives}))
elif args[2] == "list":
    out.write_text((state / "listing").read_text())
elif args[2] == "snapshot":
    data = (state / "file").read_bytes()
    out.write_bytes({"altered": data + b"x", "swapped": b"B" + data[1:]}.get(mode, data))
    print(json.dumps({"etag": '"rev-1"', "file_id": "space-1!f", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}))
    if mode == "flood": print("x" * 200000)
else:
    sys.exit(3)
'''


def meta(version=m.VERSION):
    return {m.META + "protocolVersion": version, m.META + "clientCapabilities": {}}


def request(method, i=1, **params):
    return {"jsonrpc": "2.0", "id": i, "method": method, "params": {"_meta": meta(), **params}}


def call(name, i=1, **args):
    return request("tools/call", i, name="opencloud_" + name, arguments=args)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = pathlib.Path(temp.name).resolve()
        self.program = self.state / "client"
        self.program.write_text(FAKE % (sys.executable, str(self.state)))
        self.program.chmod(0o700)
        (self.state / "calls").touch()
        (self.state / "file").write_text(TEXT, encoding="utf-8")
        (self.state / "listing").write_text(json.dumps({"entries": [{"name": "a.md", "type": "file"}, {"name": "Sub", "type": "folder"}], "depth": 1, "count": 2}))
        self.mode("ok")
        self.server = m.Server(m.OpenCloud(m.Client(self.program), "Root", ["Docs/a.md"], ["Docs"]))

    def mode(self, name):
        (self.state / "mode").write_text(name)

    def calls(self):
        return [json.loads(line) for line in (self.state / "calls").read_text().splitlines()]

    def ask(self, req):
        reply = self.server.handle(req)
        check_schema(req, reply)
        return reply

    def ok(self, req):
        result = self.ask(req)["result"]
        self.assertFalse(result["isError"], result)
        return json.loads(result["content"][0]["text"])

    def denied(self, req):
        result = self.ask(req)["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(result["content"], [{"type": "text", "text": m.DENIED}])


def check_schema(req, reply):
    path = os.environ.get("MCP_SCHEMA")
    if not path or reply is None:
        return
    import jsonschema
    schema = json.loads(pathlib.Path(path).read_text())
    key = "$defs" if "$defs" in schema else "definitions"
    kind = "JSONRPCErrorResponse"
    if "result" in reply:
        kind = {"server/discover": "DiscoverResultResponse", "tools/list": "ListToolsResultResponse", "tools/call": "CallToolResultResponse"}[req["method"]]
    elif reply["error"]["code"] == -32022:
        kind = "UnsupportedProtocolVersionError"
    jsonschema.validate(reply, {"$schema": schema["$schema"], key: schema[key], "$ref": f"#/{key}/{kind}"})


class Protocol(Base):
    def test_requests_stand_alone(self):
        self.assertEqual(self.ok(call("allowed_paths")), {"files": ["Docs/a.md"], "folders": ["Docs"]})
        found = self.ask(request("server/discover", "x"))
        self.assertEqual(found["id"], "x")
        self.assertEqual(found["result"]["supportedVersions"], ["2026-07-28"])
        for method in ("server/discover", "tools/list"):
            r = self.ask(request(method))["result"]
            self.assertEqual((r["resultType"], r["cacheScope"]), ("complete", "private"))
            self.assertEqual(r, self.ask(request(method))["result"])

    def test_only_read_tools_exist(self):
        tools = self.ask(request("tools/list"))["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], sorted("opencloud_" + n for n in ("allowed_paths", "list_directory", "read", "read_page", "stat")))
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        for name in ("edit", "create", "delete", "patch_text"):
            self.assertEqual(self.ask(call(name, path="Docs/a.md"))["error"]["code"], -32602)

    def test_old_clients_are_told_the_supported_version(self):
        old = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        self.assertIn("2026-07-28", self.ask(old)["error"]["message"])
        r = self.ask({**request("tools/list"), "params": {"_meta": meta("2025-11-25")}})["error"]
        self.assertEqual((r["code"], r["data"]), (-32022, {"supported": ["2026-07-28"], "requested": "2025-11-25"}))

    def test_malformed_requests(self):
        good = request("tools/list")
        no_capabilities = {m.META + "protocolVersion": m.VERSION}
        for bad, code in [
            ([], -32600), ({**good, "jsonrpc": "1.0"}, -32600), ({**good, "id": 1.5}, -32600), ({**good, "id": True}, -32600),
            ({**good, "id": "x" * 129}, -32600), ({**good, "extra": 1}, -32600), ({**good, "params": []}, -32602),
            ({**good, "params": {}}, -32602), ({**good, "params": {"_meta": no_capabilities}}, -32602),
            (request("tools/list", cursor="x"), -32602), (request("tools/call", name=3), -32602),
            (request("tools/call", name="opencloud_stat", other=1), -32602), (request("ping"), -32601),
        ]:
            self.assertEqual(self.ask(bad)["error"]["code"], code, bad)


class Unexpected(Base):
    def test_no_error_ends_the_server_or_leaks(self):
        for kind in (OverflowError, IndexError, ZeroDivisionError, RuntimeError, MemoryError, m.Refused):
            def broken(name, args, kind=kind):
                raise kind("secret detail")
            self.server.backend.call = broken
            self.denied(call("allowed_paths"))


class Reading(Base):
    def test_pages_rebuild_the_file(self):
        stat = self.ok(call("stat", path="Docs/a.md"))
        self.assertEqual(stat["characters"], len(TEXT))
        pin = {"etag": stat["etag"], "file_id": stat["file_id"]}
        parts, offset = [], 0
        while offset is not None:
            page = self.ok(call("read_page", path="Docs/a.md", offset=offset, **pin))
            self.assertLessEqual(len(page["text"]), m.PAGE_CHARS)
            parts.append(page["text"])
            offset = page["next_offset"]
        self.assertEqual("".join(parts), TEXT)
        self.assertEqual(self.calls()[1][:5], ["transfer", "opencloud", "snapshot", "--path", "/dav/spaces/space-1/Root/Docs/a.md"])
        self.assertTrue(all(c[:3] in (["api", "opencloud", "GET"], ["transfer", "opencloud", "snapshot"]) for c in self.calls()))
        for change in ({"etag": '"rev-2"'}, {"file_id": "space-1!g"}, {"offset": len(TEXT) + 1}):
            self.denied(call("read_page", **{"path": "Docs/a.md", "offset": 0, **pin, **change}))

    def test_small_and_large_reads(self):
        self.assertEqual(self.ok(call("read", path="Docs/a.md"))["text"], TEXT)
        (self.state / "file").write_bytes(b"x" * m.MAX_FILE)
        self.assertEqual(self.ok(call("read", path="Docs/a.md"))["size"], m.MAX_FILE)
        (self.state / "file").write_text("hello")
        self.assertEqual(self.ok(call("read", path="Docs/a.md"))["text"], "hello")
        (self.state / "file").write_bytes(b"\xff\xfe")
        self.denied(call("read", path="Docs/a.md"))
        (self.state / "file").write_bytes(b"x" * (m.MAX_FILE + 1))
        self.denied(call("stat", path="Docs/a.md"))
        self.denied(call("read", path="Docs/a.md"))

    def test_scope_is_checked_before_the_client_runs(self):
        for path in ("../Docs/a.md", "Docs", "Docs/b.md", "/Docs/a.md", "Docs//a.md", "Docs/%61.md", "Docs/a.md ", "docs/a.md", "", 5, None, ["Docs/a.md"]):
            self.denied(call("stat", path=path))
        for path in (".", "Docs/", "Docs/Sub", "..", "Docs/a.md"):
            self.denied(call("list_directory", directory=path))
        self.denied(call("stat"))
        self.denied(call("stat", path="Docs/a.md", extra="x"))
        for offset in (-1, "0", True, 1.0, m.MAX_FILE + 1):
            self.denied(call("read_page", path="Docs/a.md", offset=offset, etag='"rev-1"', file_id="space-1!f"))
        self.assertEqual(self.calls(), [])

    def test_a_tree_opens_only_markdown_below_it(self):
        self.server = m.Server(m.OpenCloud(m.Client(self.program), "Root", ["Docs/a.txt"], [], ["Tasks", "Notes/Open"]))
        for path in ("Tasks/a.md", "Tasks/Sub/Deep/a.md", "Notes/Open/a b.md", "Docs/a.txt"):
            self.assertEqual(self.ok(call("read", path=path))["text"], TEXT)
        for path in ("Tasks", "Tasks/Sub", "Notes/Open"):
            self.assertEqual(len(self.ok(call("list_directory", directory=path))["entries"]), 2)
        self.assertEqual(self.ok(call("allowed_paths")), {"files": ["Docs/a.txt"], "folders": [], "all_markdown_below": ["Notes/Open", "Tasks"]})
        before = self.calls()
        for path in ("Tasks", "Tasks.md", "Tasks2/a.md", "TasksX/a.md", "tasks/a.md", "Tasks/a.txt", "Tasks/a.md.key", "Tasks/a.MD", "Tasks/key", "Tasks/../a.md", "Tasks/../Docs/a.md",
                     "Tasks/./a.md", "Tasks//a.md", "Tasks/%2e%2e/a.md", "Tasks\\..\\a.md", "Notes/a.md", "Notes/Opener/a.md", "a.md", "Docs/a.md", "x/Tasks/a.md"):
            self.denied(call("read", path=path))
            self.denied(call("stat", path=path))
        for path in (".", "Notes", "Tasks/", "Tasks/..", "Tasks2", "Docs", ""):
            self.denied(call("list_directory", directory=path))
        self.assertEqual(self.calls(), before)
        for bad in (".", "", "..", "Tasks/", "/Tasks", "Tasks/../x"):
            with self.assertRaises(m.Refused):
                m.OpenCloud(m.Client(self.program), "Root", trees=[bad])

    def test_listing(self):
        self.assertEqual(len(self.ok(call("list_directory", directory="Docs"))["entries"]), 2)
        one = {"name": "a", "type": "file"}
        for bad in (
            {"entries": [{"name": "../x", "type": "file"}], "depth": 1, "count": 1}, {"entries": [{"name": "a/b", "type": "file"}], "depth": 1, "count": 1},
            {"entries": [one, one], "depth": 1, "count": 2}, {"entries": [one], "depth": 2, "count": 1}, {"entries": [one], "depth": 1, "count": 2},
            {"entries": [{**one, "type": "link"}], "depth": 1, "count": 1}, {"entries": [{**one, "size": 1}], "depth": 1, "count": 1},
            {"entries": [{"name": f"f{i}", "type": "file"} for i in range(257)], "depth": 1, "count": 257}, [], {},
        ):
            (self.state / "listing").write_text(json.dumps(bad))
            self.denied(call("list_directory", directory="Docs"))

    def test_client_failures_give_no_detail(self):
        for mode in ("fail", "altered", "swapped", "flood", "two"):
            self.mode(mode)
            self.denied(call("stat", path="Docs/a.md"))

    def test_untrusted_client_is_refused(self):
        link = self.state / "link"
        link.symlink_to(self.program)
        loose = self.state / "loose"
        loose.write_text("#!/bin/sh\n")
        loose.chmod(0o722)
        plain = self.state / "plain"
        plain.write_text("x")
        plain.chmod(0o600)
        for path in (link, loose, plain, self.state, self.state / "missing", "client"):
            with self.assertRaises(m.Refused):
                m.Client(path)


class Process(Base):
    def start(self, *extra):
        p = subprocess.Popen([sys.executable, "-B", str(HERE / "opencloud_mcp.py"), "--client", str(self.program), "--root", "Root", "--allow-path", "Docs/a.md", *extra],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdin.close(), p.stdout.close(), p.stderr.close()))
        return p

    def send(self, p, *messages):
        for x in messages:
            p.stdin.write((x if isinstance(x, bytes) else json.dumps(x).encode()) + b"\n")
        p.stdin.flush()

    def reply(self, p):
        return json.loads(p.stdout.readline())

    def child(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                return int((self.state / "pid").read_text())
            except (FileNotFoundError, ValueError):
                time.sleep(0.02)
        self.fail("client did not start")

    def gone(self, pid):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.02)
        return False

    def test_bad_frames_do_not_stop_the_server(self):
        p = self.start()
        for bad in (b"{", b"\xff", b'{"a":1,"a":2}', b'{"jsonrpc":"2.0","id":NaN}', b"[" * 5000):
            self.send(p, bad)
            r = self.reply(p)
            self.assertEqual(r["error"]["code"], -32700)
            self.assertNotIn("id", r)
        self.send(p, {"jsonrpc": "2.0", "method": "notifications/initialized"}, call("stat", "s", path="Docs/a.md"))
        r = self.reply(p)
        self.assertEqual((r["id"], r["result"]["isError"]), ("s", False))
        p.stdin.close()
        self.assertEqual(p.wait(10), 0)
        self.assertEqual(p.stderr.read(), b"")

    def test_oversized_frame_ends_the_session(self):
        p = self.start()
        p.stdin.write(b"x" * (m.MAX_FRAME + 1))
        p.stdin.flush()
        self.assertEqual(self.reply(p)["error"]["code"], -32700)
        self.assertEqual(p.wait(10), 0)

    def test_cancel_stops_the_client_and_sends_nothing_for_it(self):
        self.mode("hang")
        p = self.start()
        self.send(p, call("stat", 1, path="Docs/a.md"), call("stat", 2, path="Docs/a.md"), request("tools/list", 3))
        pid = self.child()
        cancelled = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 2}}
        self.send(p, {**cancelled, "params": {"requestId": "1"}}, cancelled)  # "1" is not 1
        time.sleep(0.2)
        os.kill(pid, 0)
        self.mode("ok")
        self.send(p, {**cancelled, "params": {"requestId": 1}})
        self.assertEqual(self.reply(p)["id"], 3)
        self.assertTrue(self.gone(pid))
        self.send(p, call("stat", 1, path="Docs/a.md"))
        r = self.reply(p)
        self.assertEqual((r["id"], r["result"]["isError"]), (1, False))

    def test_closing_input_stops_the_client(self):
        self.mode("hang")
        p = self.start()
        self.send(p, call("stat", path="Docs/a.md"))
        pid = self.child()
        p.stdin.close()
        self.assertEqual(p.wait(10), 0)
        self.assertTrue(self.gone(pid))
        self.assertEqual(p.stdout.read(), b"")

    def test_waiting_requests_are_bounded(self):
        self.mode("hang")
        p = self.start()
        self.send(p, call("stat", 0, path="Docs/a.md"))
        self.child()
        self.send(p, call("stat", 0, path="Docs/a.md"))
        self.assertEqual((lambda r: (r["id"], r["error"]["code"]))(self.reply(p)), (0, -32600))
        self.send(p, *(request("tools/list", i) for i in range(1, m.MAX_WAITING + 2)))
        self.assertEqual(self.reply(p)["id"], m.MAX_WAITING + 1)

    def test_start_requires_scope(self):
        base = [sys.executable, "-B", str(HERE / "opencloud_mcp.py")]
        whole = ["--client", str(self.program), "--root", "Root"]
        self.assertEqual(subprocess.run(base + whole + ["--allow-tree", "Tasks"], capture_output=True, stdin=subprocess.DEVNULL).returncode, 0)
        for args in ([], whole + ["--allow-tree", "."], whole + [x for i in range(9) for x in ("--allow-tree", f"T{i}")],
                     ["--client", str(self.program), "--root", "Root"],
                     ["--client", str(self.program), "--root", "../x", "--allow-path", "a"],
                     ["--client", str(self.program), "--root", "a/b", "--allow-path", "a"],
                     ["--client", str(self.program), "--root", "Root", "--allow-path", "../a"],
                     ["--client", str(self.state / "none"), "--root", "Root", "--allow-path", "a"]):
            self.assertEqual(subprocess.run(base + args, capture_output=True, stdin=subprocess.DEVNULL).returncode, 2, args)


class DriveTest(Base):
    """GoreeCloud Drive by its own name: one whole Drive, named by its ID."""
    SPACE = "mount-1$space-1"

    def setUp(self):
        super().setUp()
        self.server = m.Server(m.Drive(m.Client(self.program), self.SPACE, ["Start.md"], ["."], ["Tasks"]), m.DRIVE_TOOLS, m.DRIVE)

    def drive(self, name, **args):
        return request("tools/call", 1, name="drive_" + name, arguments=args)

    def test_names_say_drive_only(self):
        said = json.dumps([self.ask(request("tools/list")), self.ask(request("server/discover"))])
        self.assertEqual(said.count('"name": "drive_'), 5)
        self.assertNotIn("opencloud", said.lower())
        self.assertIn("error", self.ask(self.drive("stat", path="Start.md") | {"params": {"_meta": meta(), "name": "opencloud_stat", "arguments": {"path": "Start.md"}}}))

    def test_reads_only_what_is_permitted_in_that_drive(self):
        self.assertEqual(self.ok(self.drive("read", path="Start.md"))["text"], TEXT)
        self.assertEqual(self.ok(self.drive("read", path="Tasks/Deep/a.md"))["text"], TEXT)
        self.ok(self.drive("list_directory", directory="."))
        self.assertEqual([c[:5] for c in self.calls()], [
            ["transfer", "drive", "snapshot", "--path", f"/dav/spaces/{self.SPACE}/Start.md"],
            ["transfer", "drive", "snapshot", "--path", f"/dav/spaces/{self.SPACE}/Tasks/Deep/a.md"],
            ["transfer", "drive", "list", "--path", f"/dav/spaces/{self.SPACE}"]])
        for path in ("Other.md", "Tasks/a.json", "../x.md", "Tasks/../Other.md", "/Start.md"):
            self.denied(self.drive("read", path=path))
        self.assertEqual(len(self.calls()), 3)

    def test_the_drive_id_is_strict(self):
        for space in ("", "a", "a$", "a$b/c", "a$b$c", "../a$b", "a$b?x", None, 5):
            with self.assertRaises(m.Refused):
                m.Drive(None, space, ["a"])

    def test_command_line_wants_a_root_or_a_drive(self):
        base = [sys.executable, m.__file__, "--client", str(self.program)]
        run = lambda *more: subprocess.run(base + list(more), capture_output=True, stdin=subprocess.DEVNULL).returncode
        self.assertEqual(run("--space", self.SPACE, "--allow-path", "a"), 0)
        self.assertEqual(run("--space", "bad", "--allow-path", "a"), 2)
        self.assertEqual(run("--space", self.SPACE, "--root", "Root", "--allow-path", "a"), 2)
        self.assertEqual(run("--allow-path", "a"), 2)


if __name__ == "__main__":
    unittest.main()
