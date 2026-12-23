# SPDX-License-Identifier: Apache-2.0
"""Offline tests with a disposable stand-in client and made-up results. Nothing is searched."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import searxng_mcp as x  # noqa: E402

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
FAKE = r'''#!%s
import json, os, pathlib, sys
state = pathlib.Path(%r)
a = sys.argv[1:]
words, out = pathlib.Path(a[a.index("--query-file") + 1]), pathlib.Path(a[a.index("--output") + 1])
(state / "calls").write_text(json.dumps({"args": a, "query": words.read_text(), "mode": words.stat().st_mode & 0o777, "folder": words.parent.stat().st_mode & 0o777}))
out.write_text((state / "reply").read_text())
sys.exit(int((state / "code").read_text()))
'''


def call(**args):
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"_meta": META, "name": "web_search", "arguments": args}}


def hit(i, **more):
    return {"title": f"Title {i}", "url": f"https://example.com/{i}", "content": "words " * 100, "engine": "made-up", "thumbnail": "https://tracker.example/x", "score": 1.0, **more}


class Searching(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = pathlib.Path(temp.name).resolve()
        self.write("client", FAKE % (sys.executable, str(self.dir))).chmod(0o700)
        self.write("code", "0")
        self.reply([hit(i) for i in range(20)])

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        path.chmod(0o600)
        return path

    def reply(self, results, **more):
        self.write("reply", json.dumps({"query": "q", "results": results, "unresponsive_engines": [], **more}))

    def result(self, **args):
        return x.Server(x.Search(x.Client(str(self.dir / "client"))), x.TOOLS, x.SERVER, open_world=True).handle(call(**args))["result"]

    def ask(self, query="caddy unix socket"):
        r = self.result(query=query)
        self.assertFalse(r["isError"], r)
        return json.loads(r["content"][0]["text"])

    def test_results_are_short_and_few(self):
        r = self.ask()
        self.assertEqual(len(r["results"]), x.RESULTS)
        self.assertEqual(sorted(r["results"][0]), ["text", "title", "url"])
        self.assertLessEqual(len(r["results"][0]["text"]), 240)
        self.assertNotIn("tracker.example", json.dumps(r))
        self.assertNotIn("note", r)

    def test_the_words_travel_in_a_private_file(self):
        self.ask("  privé & 'quoted' --flag  ")
        seen = json.loads((self.dir / "calls").read_text())
        self.assertEqual((seen["query"], seen["mode"], seen["folder"]), ("privé & 'quoted' --flag", 0o600, 0o700))
        self.assertNotIn("quoted", " ".join(seen["args"]))
        self.assertEqual([a for a in seen["args"] if not a.startswith("/")], ["search", "searxng", "--query-file", "--output", "--confirm-upstream"])

    def test_odd_results_are_skipped_or_cleaned(self):
        self.reply([hit(1, url="javascript:alert(1)"), hit(2, url="https://example.com/\nx"), hit(3, url=5), hit(4, url="https://e.com/" + "x" * 600), hit(5), hit(5),
                    hit(6, title=None, content=None), hit(7, title="a\x1b[31m\n\tb", content="c\u202ed")], unresponsive_engines=[["made-up", "timeout"]])
        r = self.ask()
        self.assertEqual([h["url"][-1] for h in r["results"]], ["5", "6", "7"])
        self.assertEqual((r["results"][1]["title"], r["results"][2]["title"], r["results"][2]["text"]), ("", "a [31m b", "c d"))
        self.assertEqual(r["note"], "1 search engines did not answer")

    def test_nothing_found_is_an_answer(self):
        self.reply([])
        self.assertEqual(self.ask(), {"results": []})

    def test_bad_words_never_reach_the_client(self):
        for args in ({}, {"query": ""}, {"query": "  "}, {"query": 5}, {"query": "x" * 201}, {"query": "a\nb"}, {"query": "a", "engine": "x"}):
            self.assertTrue(self.result(**args)["isError"], args)
        self.assertFalse((self.dir / "calls").exists())

    def test_failures(self):
        self.write("code", "1")
        self.assertTrue(self.result(query="a")["isError"])
        self.write("code", "0")
        for text in ("", "{}", '{"results": 5}', '{"results": [{}]}'):
            self.write("reply", text)
            self.assertTrue(self.result(query="a")["isError"], text)

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_over_stdio(self):
        program = [sys.executable, "-B", str(HERE / "searxng_mcp.py"), "--config"]
        for bad in ({}, {"client": "client"}, {"client": str(self.dir / "client"), "x": 1}):
            self.assertEqual(subprocess.run([*program, str(self.write("bad.json", json.dumps(bad)))], capture_output=True, stdin=subprocess.DEVNULL, timeout=60).returncode, 2)
        p = subprocess.Popen([*program, str(self.write("config.json", json.dumps({"client": str(self.dir / "client")})))], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": {"_meta": META}}).encode() + b"\n")
        p.stdin.flush()
        tool, = json.loads(p.stdout.readline())["result"]["tools"]
        p.communicate(timeout=20)
        self.assertEqual((tool["name"], tool["annotations"], tool["inputSchema"]["required"]), ("web_search", {"readOnlyHint": True, "openWorldHint": True}, ["query"]))


if __name__ == "__main__":
    unittest.main()
