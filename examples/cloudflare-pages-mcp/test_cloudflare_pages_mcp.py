# SPDX-License-Identifier: Apache-2.0
"""Offline tests with a disposable stand-in client and made-up sites."""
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
import cloudflare_pages_mcp as c  # noqa: E402

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"_meta": META, "name": "pages_status", "arguments": {}}}
FAKE = "#!%s\nimport pathlib, sys\nstate = pathlib.Path(%r)\n(state / 'calls').write_text(' '.join(sys.argv[1:]))\nown = state / ('reply-' + sys.argv[1])\nprint((own if own.exists() else state / 'reply').read_text())\nsys.exit(int((state / 'code').read_text()))\n"


def deployed(day, status="success", commit="a" * 40, id="deployment-id-1"):
    return {"id": id, "url": "https://hash1.site.pages.dev", "environment": "production", "created_on": f"2026-11-{day}T00:37:54.422027Z",
            "stage": {"name": "deploy", "status": status}, "branch": "main", "commit": commit}


def site(name="site", live=None, newest=None, **more):
    live = live or deployed(15)
    return {"name": name, "domains": ["site.pages.dev", "www.example.com"], "canonical_deployment": live, "latest_deployment": newest or live, "production_branch": "main", **more}


class Pages(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = pathlib.Path(temp.name).resolve()
        self.write("client", FAKE % (sys.executable, str(self.dir))).chmod(0o700)
        self.write("code", "0")
        self.reply(site())

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        path.chmod(0o600)
        return path

    def reply(self, *sites, total=None):
        self.write("reply", json.dumps({"items": sites, "count": len(sites), "total_count": len(sites) if total is None else total}))

    def result(self, request=CALL):
        return c.Server(c.Pages(c.Client(str(self.dir / "client"))), c.TOOLS, c.SERVER).handle(request)["result"]

    def ask(self):
        r = self.result()
        self.assertFalse(r["isError"], r)
        return json.loads(r["content"][0]["text"])

    def test_a_healthy_site(self):
        r = self.ask()
        self.assertEqual((r["problems"], r["more_sites"]), ([], 0))
        self.assertEqual(r["sites"], [{"name": "site", "addresses": ["site.pages.dev", "www.example.com"],
                                       "live": {"deployed": "2026-11-15T00:37", "result": "success", "branch": "main", "commit": "a" * 7}}])
        self.assertEqual((self.dir / "calls").read_text(), "projects --per-page 10")
        self.assertNotIn("deployment-id", json.dumps(r))

    def test_problems(self):
        self.reply(site(newest=deployed(16, "failure", "b" * 40)), site("empty", canonical_deployment=None, latest_deployment=None), total=12)
        r = self.ask()
        self.assertEqual(r["problems"], ["the newest deployment of site did not succeed", "empty has no live version"])
        self.assertEqual((r["sites"][0]["newest"]["commit"], r["more_sites"]), ("b" * 7, 10))

    def history(self, *versions, live="1111aaaa-live", total=None):
        self.write("reply-project", json.dumps(site(live=deployed(15, id=live))))
        self.write("reply-deployments", json.dumps({"items": versions, "count": len(versions), "total_count": len(versions) if total is None else total}))
        self.write("reply-domains", json.dumps({"items": [{"name": "www.example.com", "status": "active"}, {"name": "old.example.com", "status": None}]}))

    def test_versions(self):
        self.history(deployed(16, "failure", "b" * 40, "2222bbbb-new"), deployed(15, id="1111aaaa-live"), total=31)
        ask = lambda **a: c.Pages(c.Client(str(self.dir / "client"))).call("site_versions", a)
        r = ask(site="site")
        self.assertEqual((r["site"], r["older"], r["problems"]), ("site", 29, []))
        self.assertEqual(r["addresses"], [{"name": "www.example.com", "state": "active"}, {"name": "old.example.com", "state": "unknown"}])
        self.assertEqual(r["versions"], [
            {"version": "2222bbbb", "deployed": "2026-11-16T00:37", "result": "failure", "branch": "main", "commit": "b" * 7, "for": "production"},
            {"version": "1111aaaa", "deployed": "2026-11-15T00:37", "result": "success", "branch": "main", "commit": "a" * 7, "for": "production", "live": True}])
        for bad in ({}, {"site": "../x"}, {"site": "--help"}, {"site": "Site"}, {"site": 5}, {"site": "site", "x": "1"}):
            with self.assertRaises(c.Refused, msg=str(bad)):
                ask(**bad)
        self.write("reply-deployments", '{"items": [{}]}')
        with self.assertRaises(c.FAILURES):
            ask(site="site")

    def test_unusable_replies_and_arguments_are_refused(self):
        for text in ("", "{}", '{"items": 5}', '{"items": [{}]}'):
            self.write("reply", text)
            self.assertTrue(self.result()["isError"], text)
        self.reply(site())
        self.write("code", "1")
        self.assertTrue(self.result()["isError"])
        self.assertTrue(self.result({**CALL, "params": {**CALL["params"], "arguments": {"project": "x"}}})["isError"])
        self.write("code", "0")
        with self.assertRaises(c.Refused):
            c.Pages(c.Client(str(self.dir / "client"))).call("pages_status", {"project": "x"})

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_save_and_answer_as_programs(self):
        program = [sys.executable, "-B", str(HERE / "cloudflare_pages_mcp.py"), "--config"]
        run = lambda *a: subprocess.run([*program, *a], capture_output=True, stdin=subprocess.DEVNULL, timeout=60).returncode
        direct = str(self.write("direct.json", json.dumps({"client": str(self.dir / "client")})))
        saved = str(self.write("saved-settings.json", json.dumps({"saved_report": str(self.dir / "saved.json"), "max_age_minutes": 180})))
        self.history(deployed(15, id="1111aaaa-live"))
        for i, want in enumerate(("no readable report", None)):
            p = subprocess.Popen([*program, saved], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            p.stdin.write(json.dumps(CALL).encode() + b"\n")
            p.stdin.flush()
            r = json.loads(json.loads(p.stdout.readline())["result"]["content"][0]["text"])
            p.communicate(timeout=20)
            self.assertTrue(want in r["problems"][0] if want else r["problems"] == [] and r["sites"][0]["name"] == "site", r)
            if i == 0:
                self.assertEqual(run(direct, "--save", str(self.dir / "saved.json")), 0)
        commands = c.Commands()
        ask = lambda name, **a: c.SavedPages(c.Saved(commands, str(self.dir / "saved.json"), 180, "Cloudflare Pages", c.PARTS)).call(name, a)
        self.assertNotIn("history", ask("pages_status"))
        self.assertEqual([(v["version"], v["live"]) for v in ask("site_versions", site="site")["versions"]], [("1111aaaa", True)])
        self.assertEqual(ask("site_versions", site="other")["problems"], ["the last report has no versions of other"])
        old = json.loads((self.dir / "saved.json").read_text())
        del old["history"]  # as saved by the version before this one
        self.write("saved.json", json.dumps(old))
        self.assertEqual((ask("pages_status")["problems"], len(ask("site_versions", site="site")["problems"])), ([], 1))
        self.assertEqual(run(saved, "--save", str(self.dir / "x.json")), 2)
        for bad in ({}, {"client": "client"}, {"client": str(self.dir / "client"), "x": 1}, {"saved_report": "x", "max_age_minutes": 5}, {"saved_report": "/x", "max_age_minutes": True}):
            self.assertEqual(run(str(self.write("bad.json", json.dumps(bad)))), 2, bad)


if __name__ == "__main__":
    unittest.main()
