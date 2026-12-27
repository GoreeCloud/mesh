# SPDX-License-Identifier: Apache-2.0
"""Offline tests with made-up replies and keys. Porkbun is never contacted."""
import datetime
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
import porkbun_mcp as b  # noqa: E402

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
KEYS = {"api_key": "made_up_public_key_0001", "secret_api_key": "made_up_hidden_key_0002"}


class Domain(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = pathlib.Path(temp.name).resolve()
        self.write("keys.json", json.dumps(KEYS))
        self.settings = {"domain": "example.com", "keys_file": str(self.dir / "keys.json")}
        self.calls = []
        self.about = {"domain": "example.com", "status": "ACTIVE", "tld": "com", "expireDate": self.day(200), "autoRenew": 1, "securityLock": "1", "whoisPrivacy": 1, "owner": "A Person"}
        self.replies = {"/domain/get/": {"domain": self.about}, "/domain/getNs/": {"ns": ["b.ns.example", "a.ns.example"]},
                        "/dns/retrieve/": {"records": [self.record("A", "secretbox.example.com", "192.0.2.4"), self.record("A", "app.example.com", "192.0.2.4"),
                                                       self.record("TXT", "example.com", "secretbox-text " + "x" * 400), self.record("MX", "example.com", "mail.example.net", "10")]}}

    @staticmethod
    def record(kind, name, content, prio="0"):
        return {"id": "991", "type": kind, "name": name, "content": content, "ttl": "600", "prio": prio, "notes": "a private note"}

    @staticmethod
    def day(days):
        return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days, hours=1)).strftime("%Y-%m-%d %H:%M:%S")

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        path.chmod(0o600)
        return path

    def config(self):
        return b.Config(str(self.write("config.json", json.dumps(self.settings))))

    def fetch(self, path, keys):
        self.calls.append((path, keys))
        return json.dumps({"status": "SUCCESS", **self.replies[path.removesuffix("example.com")]}).encode()

    def ask(self):
        return b.Domain(self.config(), self.fetch).call("domain_status", {})

    def test_a_healthy_domain(self):
        r = self.ask()
        self.assertEqual({k: v for k, v in r.items() if k not in ("checked", "expires")},
                         {"problems": [], "domain": "example.com", "days_left": 200, "renews_itself": True, "locked": True, "owner_details_hidden": True,
                          "name_servers": ["a.ns.example", "b.ns.example"], "dns_records": {"A": 2, "MX": 1, "TXT": 1}})
        self.assertEqual([c[0] for c in self.calls], ["/domain/get/example.com", "/domain/getNs/example.com", "/dns/retrieve/example.com"])
        for hidden in ("secretbox", "192.0.2", "A Person", *KEYS.values()):
            self.assertNotIn(hidden, json.dumps(r))

    def records(self, **args):
        self.calls.clear()
        return b.Domain(self.config(), self.fetch).call("dns_records", args)

    def test_records_are_complete_and_grouped(self):
        r = self.records()
        self.assertEqual((r["domain"], r["all_records"], r["shown"]), ("example.com", 4, 4))
        self.assertEqual(r["records"], [
            {"type": "A", "names": ["app.example.com", "secretbox.example.com"], "value": "192.0.2.4", "ttl": 600},
            {"type": "MX", "names": ["example.com"], "value": "mail.example.net", "ttl": 600, "priority": "10"},
            {"type": "TXT", "names": ["example.com"], "value": "secretbox-text " + "x" * 400, "ttl": 600}])
        self.assertEqual([c[0] for c in self.calls], ["/dns/retrieve/example.com"])
        for hidden in ("private note", "991", *KEYS.values()):
            self.assertNotIn(hidden, json.dumps(r))
        self.assertEqual([x["type"] for x in self.records(type="mx")["records"]], ["MX"])
        self.assertEqual(self.records(name="APP.")["records"][0]["names"], ["app.example.com"])
        self.assertEqual((self.records(type="CAA", name="")["records"], self.records(type="CAA")["all_records"]), ([], 4))

    def test_odd_records_and_arguments_are_refused(self):
        for bad in ({"content": "two\nlines"}, {"content": "x" * 5000}, {"content": None}, {"ttl": "soon"}, {"name": 5}):
            with self.assertRaises(b.FAILURES, msg=str(bad)):
                self.replies["/dns/retrieve/"] = {"records": [{**self.record("A", "a.example.com", "192.0.2.4"), **bad}]}
                self.records()
        for bad in ({"domain": "x.com"}, {"name": "a b"}, {"name": "../x"}, {"type": 5}, {"type": "A", "x": ""}, []):
            with self.assertRaises(b.Refused, msg=str(bad)):
                b.Domain(self.config(), self.fetch).call("dns_records", bad)
        with self.assertRaises(b.FAILURES):
            b.Domain(self.config(), self.fetch).call("delete", {})

    def test_problems(self):
        self.about.update(expireDate=self.day(12), autoRenew=0, securityLock=0, status="ON HOLD")
        self.assertEqual(self.ask()["problems"], ["the domain is ON HOLD, not active", "the domain expires in 12 days and will not renew by itself", "the domain is not locked against transfer"])
        self.about.update(expireDate=self.day(200), securityLock=1, status="ACTIVE")
        self.assertEqual(self.ask()["problems"], ["the domain will not renew by itself"])

    def test_unusable_replies(self):
        for key, value in (("domain", "other.com"), ("expireDate", "soon"), ("autoRenew", 2), ("securityLock", None)):
            with self.assertRaises(b.FAILURES, msg=key):
                old, self.about[key] = self.about[key], value
                try:
                    self.ask()
                finally:
                    self.about[key] = old
        for bad in (b"", b"[]", b'{"status":"ERROR"}', b'{"status":"SUCCESS"}'):
            with self.assertRaises(b.FAILURES):
                b.Domain(self.config(), lambda *_, bad=bad: bad).call("domain_status", {})
        for path in self.replies:
            old = self.replies[path]
            self.replies[path] = {**old, "status": "ERROR"}
            with self.assertRaises(b.Refused, msg=path):
                self.ask()
            self.replies[path] = old
        with self.assertRaises(b.Refused):
            b.Domain(self.config(), self.fetch).call("domain_status", {"domain": "x.com"})

    def test_keys_never_follow_a_redirect(self):
        with self.assertRaises(b.Refused):
            b.Stay().redirect_request(None, None, 302, "", {}, "https://elsewhere.example/")

    def test_bad_settings(self):
        good = dict(self.settings)
        self.config()
        for change in ({"domain": "example.com/../x"}, {"domain": "EXAMPLE.com"}, {"domain": "localhost"}, {"keys_file": "keys.json"}, {"warn_days": 0}, {"extra": 1}):
            self.settings = {**good, **change}
            with self.assertRaises(b.FAILURES, msg=str(change)):
                self.config()
        self.settings = good
        for mode in (0o644, 0o640, 0o604, 0o620):  # nobody else may read or change the keys
            (self.dir / "keys.json").chmod(mode)
            with self.assertRaises(b.FAILURES, msg=oct(mode)):
                self.config()
        self.write("keys.json", json.dumps({**KEYS, "api_key": "bad key\r\nX: y"}))
        with self.assertRaises(b.FAILURES):
            self.config()

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_over_stdio(self):
        self.config()
        program = [sys.executable, "-B", str(HERE / "porkbun_mcp.py")]
        p = subprocess.Popen([*program, "--config", str(self.dir / "config.json")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": {"_meta": META}}).encode() + b"\n")
        p.stdin.flush()
        records, tool = json.loads(p.stdout.readline())["result"]["tools"]
        p.communicate(timeout=20)
        self.assertEqual((tool["name"], tool["annotations"]["readOnlyHint"], tool["inputSchema"]["properties"]), ("domain_status", True, {}))
        self.assertEqual((records["name"], records["annotations"]["readOnlyHint"], records["inputSchema"]["required"]), ("dns_records", True, []))
        self.assertEqual(subprocess.run(program, capture_output=True, stdin=subprocess.DEVNULL, timeout=60).returncode, 2)


if __name__ == "__main__":
    unittest.main()
