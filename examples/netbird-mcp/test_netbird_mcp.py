# SPDX-License-Identifier: Apache-2.0
"""Offline tests with a disposable stand-in client and made-up devices. No NetBird server is contacted."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import netbird_mcp as n  # noqa: E402

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"_meta": META, "name": "netbird_devices", "arguments": {}}}
FAKE = r'''#!%s
import json, pathlib, sys, time
state = pathlib.Path(%r)
with open(state / "calls", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
mode = (state / "mode").read_text()
if mode == "fail": print("secret detail"); sys.exit(1)
if mode == "hang": time.sleep(60)
pathlib.Path(sys.argv[-1]).write_text((state / "peers").read_text())
'''


def peer(name, connected=True, **more):
    return {"name": name, "connected": connected, "last_seen": "2026-12-06T10:50:36.123456789Z", "os": "Linux 6", "version": "0.83.2", "login_expired": False,
            "approval_required": False, "ip": "192.0.2.7", "connection_ip": "198.51.100.9", "city_name": "Sampletown", "country_code": "ZZ", "user_id": "user-1",
            "id": "peer-id-1", "serial_number": "SER1", "hostname": "inner-host", "dns_label": "inner.example", "groups": [{"name": "admins"}], **more}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = pathlib.Path(temp.name).resolve()
        self.write("client", FAKE % (sys.executable, str(self.dir))).chmod(0o700)
        self.write("mode", "ok")
        self.peers(peer("server"), peer("laptop"), peer("private-phone"), peer("private-tablet", False))
        self.settings = {"client": str(self.dir / "client"), "devices": ["server", "laptop"], "always_on": ["server"]}

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        path.chmod(0o600)
        return path

    def peers(self, *rows):
        self.write("peers", json.dumps(rows))

    def config(self):
        return n.Config(str(self.write("config.json", json.dumps(self.settings))))

    def result(self, request=CALL):
        return n.Server(n.Devices(self.config()), n.TOOLS, n.SERVER).handle(request)["result"]

    def ask(self):
        r = self.result()
        self.assertFalse(r["isError"], r)
        return json.loads(r["content"][0]["text"])

    def refused(self):
        r = self.result()
        self.assertTrue(r["isError"], r)
        self.assertNotIn("secret", json.dumps(r))


class Reading(Base):
    def test_all_well(self):
        r = self.ask()
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["devices"], [{"name": "laptop", "online": True, "system": "Linux 6", "netbird": "0.83.2"},
                                        {"name": "server", "online": True, "system": "Linux 6", "netbird": "0.83.2"}])
        self.assertEqual(r["other_devices"], {"online": 1, "offline": 1})
        self.assertEqual([json.loads(x)[:3] for x in (self.dir / "calls").read_text().splitlines()], [["list", "peers", "--output"]])

    def test_private_details_never_leave(self):
        self.peers(peer("server", False), peer("private-phone"))
        text = self.result()["content"][0]["text"]
        for hidden in ("192.0.2", "198.51", "Sampletown", "ZZ", "user-1", "peer-id", "SER1", "inner", "admins", "private-phone"):
            self.assertNotIn(hidden, text)

    def test_nothing_is_named_unless_listed(self):
        self.settings = {"client": self.settings["client"]}
        self.assertEqual({k: v for k, v in self.ask().items() if k != "checked"}, {"problems": [], "devices": [], "other_devices": {"online": 3, "offline": 1}})

    def test_problems(self):
        self.settings["devices"].append("gone")
        self.peers(peer("server", False), peer("laptop", False, login_expired=True, approval_required=True), peer("private-phone", login_expired=True))
        r = self.ask()
        self.assertEqual(r["problems"], ["server is offline", "laptop needs to sign in to NetBird again", "laptop is waiting for approval in NetBird", "gone is not in NetBird"])
        self.assertEqual([d["last_seen"] for d in r["devices"]], ["2026-12-06T10:50+00:00"] * 2)

    def test_an_unlisted_device_that_waits_for_approval_is_counted_but_not_named(self):
        self.peers(peer("server"), peer("laptop"), peer("stranger-1", approval_required=True))
        r = self.result()["content"][0]["text"]
        self.assertEqual(json.loads(r)["problems"], ["1 other device waits for approval in NetBird"])
        self.peers(peer("server"), peer("laptop"), peer("stranger-1", approval_required=True), peer("stranger-2", False, approval_required=True))
        r = self.result()["content"][0]["text"]
        self.assertEqual(json.loads(r)["problems"], ["2 other devices wait for approval in NetBird"])
        self.assertNotIn("stranger", r)

    def test_two_devices_with_one_name_are_both_shown(self):
        self.peers(peer("server"), peer("server", False), peer("laptop"))
        r = self.ask()
        self.assertEqual((len(r["devices"]), r["problems"]), (3, ["server is offline"]))


class Refusing(Base):
    def test_unusable_replies(self):
        for text in ("", "{", "{}", "[1]", json.dumps([{"name": "server"}]), json.dumps([peer("server", "yes")]), json.dumps([peer(5)]),
                     json.dumps([peer("server", False, last_seen="soon")]), json.dumps([peer("server", False, last_seen=1e20)]), "[" + " " * n.MAX_REPLY + "]", json.dumps([peer("x")] * (n.MAX_DEVICES + 1))):
            self.write("peers", text)
            self.refused()

    def test_a_failing_client_gives_no_details(self):
        self.write("mode", "fail")
        self.refused()

    def test_a_hanging_client_is_stopped(self):
        self.addCleanup(setattr, n.NetBird, "seconds", n.NetBird.seconds)
        n.NetBird.seconds = 1
        self.write("mode", "hang")
        began = time.time()
        self.refused()
        self.assertLess(time.time() - began, 10)

    def test_a_cancelled_call_stops_the_client(self):
        self.write("mode", "hang")
        config = self.config()
        threading.Timer(1, config.client.cancel).start()
        began = time.time()
        with self.assertRaises(n.Refused):
            n.Devices(config).call("netbird_devices", {})
        self.assertLess(time.time() - began, 10)

    def test_arguments_are_refused_before_the_client_runs(self):
        r = self.result({**CALL, "params": {**CALL["params"], "arguments": {"resource": "setup-keys"}}})
        self.assertTrue(r["isError"])
        self.assertFalse((self.dir / "calls").exists())

    def test_bad_settings_stop_the_start(self):
        base = json.dumps(self.settings)
        changes = [lambda d: d.pop("client"), lambda d: d.update(client="client"), lambda d: d.update(extra=1), lambda d: d.update(devices="server"), lambda d: d.update(devices=[""]),
                   lambda d: d.update(devices=["server", "server"]), lambda d: d.update(always_on=["unlisted"]), lambda d: d.update(devices=[1])]
        self.config()
        for i, change in enumerate(changes):
            self.settings = json.loads(base)
            change(self.settings)
            with self.assertRaises(n.FAILURES, msg=str(i)):
                self.config()
        self.settings = json.loads(base)
        self.config()
        (self.dir / "config.json").chmod(0o620)
        with self.assertRaises(n.FAILURES):
            n.Config(str(self.dir / "config.json"))

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_over_stdio(self):
        self.config()
        p = subprocess.Popen([sys.executable, "-B", str(HERE / "netbird_mcp.py"), "--config", str(self.dir / "config.json")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        for request in ({"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": {"_meta": META}}, CALL):
            p.stdin.write(json.dumps(request).encode() + b"\n")
            p.stdin.flush()
            r = json.loads(p.stdout.readline())["result"]
            if "tools" in r:
                self.assertEqual([(t["name"], t["annotations"]["readOnlyHint"], t["inputSchema"]["properties"]) for t in r["tools"]], [("netbird_devices", True, {})])
        self.assertFalse(r["isError"])
        p.communicate(timeout=20)
        self.assertEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main()
