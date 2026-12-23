# SPDX-License-Identifier: Apache-2.0
"""Offline tests with a stand-in Docker, made-up replies and a local web server. No public service is contacted."""
import http.server
import json
import os
import pathlib
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import public_lookups_mcp as p  # noqa: E402

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
DOCKER = r'''#!%s
import json, pathlib, sys
state, a = json.loads((pathlib.Path(%r) / "docker.json").read_text()), sys.argv[1:]
if a[0] == "version": print(state["engine"])
elif a[0] == "container": print(state["containers"][a[-1]])
elif a[0] == "image": print(json.dumps(state["images"][a[-1]]))
else: sys.exit(1)
'''
A, B, OLD, NEW = ("sha256:" + c * 64 for c in "abcd")


def image(version=None, digest=OLD, tags=(), env=()):
    return {"Created": "2026-11-18T01:02:03Z", "RepoDigests": [f"x/y@{digest}"], "RepoTags": list(tags),
            "Config": {"Labels": {"org.opencontainers.image.version": version} if version else None, "Env": list(env)}}


def release(n, **more):
    return {"versionKey": {"version": n}, "isDefault": False, "isDeprecated": False, **more}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = pathlib.Path(temp.name).resolve()
        self.write("docker", DOCKER % (sys.executable, str(self.dir))).chmod(0o700)
        self.settings = {"packages": True}
        self.replies, self.sent, self.sites = {}, [], {}

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        path.chmod(0o600)
        return path

    def config(self):
        return p.Config(str(self.write("config.json", json.dumps(self.settings))))

    def fetch(self, url, data=None, method=None, **headers):
        self.sent.append((url, data, method, headers))
        reply = self.replies.get(url, (404, {}, b"{}"))
        if isinstance(reply, Exception):
            raise reply
        return reply if type(reply) is tuple else (200, {}, json.dumps(reply).encode())

    def probe(self, host):
        if isinstance(self.sites[host], Exception):
            raise self.sites[host]
        return self.sites[host]

    def ask(self, name, args=None):
        self.sent.clear()
        return p.Lookups(self.config(), p.Commands(), self.fetch, self.probe, str(self.dir / "docker")).call(name, args or {})


class Updates(Base):
    def setUp(self):
        super().setUp()
        self.state = {"engine": "28.5.2", "containers": {"web-1": A, "db-1": B},
                      "images": {A: image("v2026.8.7-ours"), B: image(env=["PG_VERSION=16.16", "SECRET=hidden"], tags=["x/y:9.2.0"])}}
        self.settings = {"apps": [{"name": "Web", "container": "web-1", "releases": "made-up/web"}]}
        self.tag("version%2F2026.11.1")

    def tag(self, tag, status=302, repo="made-up/web"):
        self.replies[f"https://github.com/{repo}/releases/latest"] = (status, {"Location": f"https://github.com/{repo}/releases/tag/{tag}"}, b"")

    def ask(self, name="app_updates", args=None):
        self.write("docker.json", json.dumps(self.state))
        r = super().ask(name, args)
        r.pop("checked")
        return {k: v for k, v in r.items() if v}

    def test_a_newer_release(self):
        self.assertEqual(self.ask(), {"updates": [{"name": "Web", "running": "2026.8.7", "newest": "2026.11.1", "releases": "made-up/web"}]})
        self.assertEqual(self.sent[0][2], "HEAD")

    def test_versions_are_compared_as_numbers(self):
        for running, newest, late in (("1.9.0", "v1.10.0", True), ("1.10.0", "1.9.9", False), ("2.0", "2.0.0", False), ("1.0.0", "1.0.0", False), ("1.0.0", "1.0.1", True)):
            self.state["images"][A] = image(running)
            self.tag(newest)
            self.assertEqual("updates" in self.ask(), late, (running, newest))

    def test_what_cannot_be_checked_never_looks_up_to_date(self):
        unknown = {"could_not_check": ["Web"]}
        for tag, status in (("nightly", 302), ("1.0.0", 301), ("1.0.0", 200), ("1.0.0", 429)):
            self.tag(tag, status)
            self.assertEqual(self.ask(), unknown, (tag, status))
        self.replies["https://github.com/made-up/web/releases/latest"] = OSError()
        self.assertEqual(self.ask(), unknown)
        self.tag("1.0.0")
        self.state["images"][A] = image()
        self.assertEqual(self.ask(), unknown)
        self.state["containers"] = {}
        self.assertEqual(self.ask(), unknown)

    def test_version_from_a_tag_the_image_or_docker_itself(self):
        self.settings["apps"] = [{"name": "Tag", "container": "db-1", "version_from": "tag", "releases": "made-up/web"},
                                 {"name": "Env", "container": "db-1", "version_from": "env:PG_VERSION", "releases": "made-up/web"}, {"name": "Docker", "releases": "moby/moby"}]
        self.tag("docker-v29.10.2", repo="moby/moby")
        r = self.ask()
        self.assertEqual([(u["running"], u["newest"]) for u in r["updates"]], [("9.2.0", "2026.11.1"), ("16.16", "2026.11.1"), ("28.5.2", "29.10.2")])
        self.assertNotIn("hidden", json.dumps(r))

    def test_a_newer_build_of_an_image(self):
        self.settings["apps"] = [{"name": "Data", "container": "db-1", "version_from": "env:PG_VERSION", "image": "library/postgres:16-alpine"}]
        manifest = "https://registry-1.docker.io/v2/library/postgres/manifests/16-alpine"
        self.replies["https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/postgres:pull"] = {"token": "made-up"}
        self.replies[manifest] = (200, {"Docker-Content-Digest": NEW}, b"")
        self.assertEqual(self.ask(), {"newer_builds": [{"name": "Data", "running": "16.16", "built": "2026-11-18", "image": "library/postgres:16-alpine"}]})
        self.assertEqual(self.sent[-1][3]["Authorization"], "Bearer made-up")
        self.replies[manifest] = (200, {"Docker-Content-Digest": OLD}, b"")
        self.assertEqual(self.ask(), {"up_to_date": ["Data"]})
        for reply in ((200, {}, b""), (429, {"Docker-Content-Digest": NEW}, b"")):
            self.replies[manifest] = reply
            self.assertEqual(self.ask(), {"could_not_check": ["Data"]})


class Addresses(Base):
    def setUp(self):
        super().setUp()
        self.settings = {"addresses": {"www.example.com": [200], "app.example.com": [200, 302]}}
        self.sites = {"www.example.com": (200, 60), "app.example.com": (302, 80)}

    def problems(self):
        return self.ask("addresses_status")["problems"]

    def test_all_well(self):
        r = self.ask("addresses_status")
        self.assertEqual((r["problems"], r["addresses"]["app.example.com"]), ([], {"status": 302, "certificate_days": 80}))

    def test_problems(self):
        self.sites = {"www.example.com": (502, 9), "app.example.com": TimeoutError()}
        self.assertEqual(self.problems(), ["www.example.com answers with status 502", "the certificate of www.example.com ends in 9 days", "app.example.com does not answer"])
        self.sites = {"www.example.com": ssl.SSLCertVerificationError(), "app.example.com": p.Refused()}
        self.assertEqual(self.problems(), ["www.example.com has a certificate that is not valid", "app.example.com does not answer"])

    def test_a_closed_port(self):
        with self.assertRaises(OSError):
            p.probe("localhost:1")


class Packages(Base):
    def setUp(self):
        super().setUp()
        self.base = "https://api.deps.dev/v3/systems/pypi/packages/made-up"
        self.versions(release("1.9.0"), release("1.10.0", isDefault=True))
        for v in ("1.9.0", "1.10.0"):
            self.replies[f"{self.base}/versions/{v}"] = {"publishedAt": "2026-08-31T17:59:54Z", "licenses": ["MIT"], "isDeprecated": False}
        self.flaws()

    def versions(self, *versions):
        self.replies[self.base] = {"versions": versions}

    def flaws(self, *flaws, **more):
        self.replies["https://api.osv.dev/v1/query"] = {**({"vulns": flaws} if flaws else {}), **more}

    @staticmethod
    def flaw(i, *fixes, severity="HIGH", aliases=(), name="Made-Up", kind="ECOSYSTEM"):
        return {"id": i, "aliases": list(aliases), "summary": "words " * 40, "database_specific": {"severity": severity},
                "affected": [{"package": {"name": name}, "ranges": [{"type": kind, "events": [{"introduced": "0"}, {"fixed": f}]} for f in fixes]}]}

    def look(self, version="latest", name="Made_up", system="pypi"):
        return self.ask("package_info", {"system": system, "name": name, "version": version})

    def test_the_newest_version(self):
        self.assertEqual(self.look(), {"found": True, "latest": "1.10.0", "released": "2026-08-31", "license": "MIT", "checked_version": "1.10.0", "vulnerabilities": []})
        self.assertEqual(json.loads(self.sent[-1][1] or self.sent[-2][1] or self.sent[-3][1]), {"version": "1.10.0", "package": {"name": "made-up", "ecosystem": "PyPI"}})

    def test_a_test_version_is_not_the_newest(self):
        self.versions(release("2.0.0.dev6", isDefault=True), release("1.10.0"), release("1.9.0"), release("3.0.0", isDeprecated=True), release("2.0.0-rc01"), release("1.11.0b2"))
        r = self.look()
        self.assertEqual((r["latest"], r["test_version"]), ("1.10.0", "2.0.0.dev6"))
        for name, early in (("33.0.0-jre", False), ("1.0.0.Final", False), ("v1.2.3+incompatible", False), ("1.0-M2", True), ("1.0.0-SNAPSHOT", True), ("2.0a1", True), ("1.0.0-canary.4", True)):
            self.assertEqual(bool(p.EARLY.search(name)), early, name)

    def test_vulnerabilities(self):
        self.flaws(self.flaw("PYSEC-1", "1.9.5", aliases=["CVE-1"]), self.flaw("GHSA-low", "1.9.9", severity="LOW"), self.flaw("GHSA-one", "1.2.0", "1.9.5", "2.0.0", aliases=["CVE-1"]),
                   self.flaw("GHSA-open"), self.flaw("GHSA-git", "abc123", kind="GIT"), self.flaw("GHSA-other", "1.9.5", name="another"), self.flaw("MAL-1", severity=None), next_page_token="x")
        r = self.look("1.9.0")
        self.assertEqual([(v["id"], v["severity"], v["fixed_in"]) for v in r["vulnerabilities"]],
                         [("MAL-1", "MALICIOUS", None), ("GHSA-one", "HIGH", "1.9.5"), ("GHSA-open", "HIGH", None), ("GHSA-git", "HIGH", None), ("GHSA-other", "HIGH", None), ("GHSA-low", "LOW", "1.9.9")])
        self.assertIn("not complete", r["note"])
        self.assertLessEqual(len(r["vulnerabilities"][0]["summary"]), 80)
        self.flaws(*[self.flaw(f"GHSA-{i}") for i in range(14)])
        r = self.look("1.9.0")
        self.assertEqual((len(r["vulnerabilities"]), r["more_vulnerabilities"]), (10, 4))

    def test_the_fix_for_a_test_version(self):
        for version, fixes, want in (
                ("2.0.0-rc.1", ["2.0.0"], "2.0.0"), ("2.0rc1", ["2.0"], "2.0"), ("1.10b1", ["1.10"], "1.10"), ("2.0.0-rc.1", ["2.0.0-rc.2", "2.0.0"], "2.0.0-rc.2"),
                ("2.0.0-alpha.5", ["2.0.0-beta.1"], "2.0.0-beta.1"), ("2.0.0", ["2.0.0-rc.2"], None), ("2.0.0-rc.2", ["2.0.0-rc.1"], None), ("2.0.0-rc.1", ["1.9.9"], None),
                ("1.9.0", ["2.0.0", "2.0.0-rc.1"], "2.0.0-rc.1"), ("v0.1.0", ["0.17.0", "0.7.0"], "0.7.0")):
            row, = p.Lookups.flaws([self.flaw("GHSA-1", *fixes)], "made-up", version)
            self.assertEqual(row["fixed_in"], want, (version, fixes))

    def test_what_is_not_known_never_looks_safe(self):
        r = self.look("7.7.7")
        self.assertNotIn("vulnerabilities", r)
        self.assertIn("does not exist", r["note"])
        self.assertEqual(self.look(name="missing"), {"found": False})
        for broken in ((500, {}, b""), (200, {}, b"[]"), OSError()):
            self.replies["https://api.osv.dev/v1/query"] = broken
            with self.assertRaises(p.FAILURES):
                self.look()
        self.flaws()
        self.replies[f"{self.base}/versions/1.9.0"] = (500, {}, b"")
        with self.assertRaises(p.Refused):
            self.look("1.9.0")

    def test_names_and_versions(self):
        self.look(system="go", name="golang.org/x/net", version="1.2.3")
        self.assertEqual(self.sent[0][0], "https://api.deps.dev/v3/systems/go/packages/golang.org%2Fx%2Fnet")
        for args in ({"name": "../x"}, {"name": "a b"}, {"name": "a?b"}, {"name": ""}, {"name": 5}, {"version": "1/2"}, {"version": ""}, {"version": "1..2"}, {"system": "docker"}, {"name": "x" * 201}):
            with self.assertRaises(p.FAILURES, msg=str(args)):
                self.look(**args)
            self.assertEqual(self.sent, [])


class Rules(Base):
    def test_only_what_is_set_up_is_offered(self):
        self.assertEqual(set(self.config().tools()), {"package_info"})
        for name, args in (("app_updates", {}), ("addresses_status", {})):
            with self.assertRaises(p.Refused):
                self.ask(name, args)
        self.settings = {"addresses": {"www.example.com": [200]}}
        with self.assertRaises(p.Refused):
            self.ask("addresses_status", {"address": "other.example.com"})
        with self.assertRaises(p.Refused):
            self.ask("package_info", {"system": "npm", "name": "x", "version": "latest"})

    def test_bad_settings(self):
        app = {"name": "Web", "container": "web-1", "releases": "a/b"}
        for bad in ({}, {"x": 1}, {"packages": 1}, {"addresses": {"https://x.com": [200]}}, {"addresses": {"x.com": []}}, {"addresses": {"x.com": ["200"]}}, {"packages": True, "certificate_days": 0},
                    {"apps": [app, app]}, {"apps": [{**app, "image": "a/b:c"}]}, {"apps": [{"name": "Web", "container": "web-1"}]}, {"apps": [{**app, "container": "-x"}]}, {"apps": [{**app, "releases": "a/b/../c"}]},
                    {"apps": [{**app, "version_from": "env:x y"}]}, {"apps": [{"name": "Web", "image": "a/b:c"}]}, {"apps": [{"name": "Web", "container": "web-1", "image": "a/b"}]}, {"apps": [{**app, "secret": 1}]}):
            self.settings = bad
            with self.assertRaises(p.FAILURES, msg=str(bad)):
                self.config()

    def test_only_listed_services_and_no_redirects(self):
        hits = []

        class Web(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(302 if self.path == "/go" else 404)
                self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *_):
                pass
        web = http.server.HTTPServer(("127.0.0.1", 0), Web)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        url = f"http://127.0.0.1:{web.server_port}"
        with self.assertRaises(p.Refused):
            p.fetch(url + "/go")
        self.assertEqual(hits, [])
        self.addCleanup(setattr, p, "HOSTS", p.HOSTS)
        p.HOSTS = {"127.0.0.1"}
        status, headers, _ = p.fetch(url + "/go")
        self.assertEqual((status, headers["Location"], p.fetch(url + "/x")[0], hits), (302, "/elsewhere", 404, ["/go", "/x"]))

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_over_stdio(self):
        self.config()
        program = [sys.executable, "-B", str(HERE / "public_lookups_mcp.py"), "--config"]
        requests = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"_meta": META, "name": "package_info", "arguments": {"system": "npm", "name": "../x", "version": "latest"}}}]
        child = subprocess.Popen([*program, str(self.dir / "config.json")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        answers = []
        for r in requests:
            child.stdin.write(json.dumps(r).encode() + b"\n")
            child.stdin.flush()
            answers.append(json.loads(child.stdout.readline())["result"])
        child.communicate(timeout=20)
        tool, = answers[0]["tools"]
        self.assertEqual((tool["name"], tool["annotations"], tool["inputSchema"]["required"]), ("package_info", {"readOnlyHint": True, "openWorldHint": True}, ["system", "name", "version"]))
        self.assertTrue(answers[1]["isError"])
        self.assertEqual(subprocess.run([*program, str(self.write("bad.json", "{}"))], capture_output=True, stdin=subprocess.DEVNULL, timeout=60).returncode, 2)


if __name__ == "__main__":
    unittest.main()
