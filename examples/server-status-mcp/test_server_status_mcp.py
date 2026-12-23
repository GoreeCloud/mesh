# SPDX-License-Identifier: Apache-2.0
"""Offline tests with disposable stand-in programs and made-up reports. No real server is read."""
import json
import os
import pathlib
import datetime
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import server_status_mcp as s  # noqa: E402

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"_meta": META, "name": "server_status", "arguments": {}}}
FAKE = r'''#!%s
import json, pathlib, sys, time
state = pathlib.Path(%r)
kind, args = pathlib.Path(sys.argv[0]).name, sys.argv[1:]
with open(state / "calls", "a") as f:
    f.write(json.dumps([kind, *args]) + "\n")
mode = (state / (kind + ".mode")).read_text()
if mode == "fail": print("secret detail"); sys.exit(1)
if mode == "hang": time.sleep(60)
if kind == "client":
    (pathlib.Path(args[-1])).write_text((state / args[3].split("/")[-1]).read_text())
else:
    sys.stdout.write((state / (kind + args[0] if kind == "systemctl" else kind + ".out")).read_text())
'''


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = pathlib.Path(temp.name).resolve()
        for kind in ("docker", "systemctl", "client"):
            self.write(kind, FAKE % (sys.executable, str(self.dir))).chmod(0o700)
            self.write(kind + ".mode", "ok")
        self.write("docker.out", "web\trunning\tUp 2 days (healthy)\nold\texited\tExited (0) 3 weeks ago\n")
        self.write("systemctl--system", "")
        self.write("systemctl--user", "")
        self.write("status", json.dumps({"protection_enabled": True, "running": True, "dns_addresses": ["192.0.2.7"]}))
        self.write("stats", json.dumps({"num_dns_queries": 200, "num_blocked_filtering": 50, "avg_processing_time": 0.0351,
                                        "time_units": "hours", "dns_queries": [0] * 24, "top_clients": [{"192.0.2.9": 5}],
                                        "top_queried_domains": [{"private.example": 9}], "top_blocked_domains": [{"ads.example": 3}]}))
        self.report(at=time.time() - 7200, result="ok", issues=[], note="kept")
        self.settings = {"disk_percent": 100, "memory_mib": 0, "containers": ["web"], "adguard_client": str(self.dir / "client"), "reports": [
            {"name": "backup", "path": str(self.dir / "report.json"), "time": "run.at", "max_age_hours": 3,
             "expect": {"run.result": ["ok", "running"]}, "empty": ["issues"], "show": ["note"]}]}

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        path.chmod(0o600)
        return path

    def report(self, at, result, issues, note):
        self.write("report.json", json.dumps({"run": {"at": at, "result": result}, "issues": issues, "note": note, "secret": "never shown"}))

    def config(self):
        return s.Config(str(self.write("config.json", json.dumps(self.settings))))

    def raw(self):
        commands = s.Fixed()
        backend = s.Status(self.config(), commands, str(self.dir / "docker"), str(self.dir / "systemctl"))
        r = s.Server(backend, s.TOOLS, s.SERVER).handle(CALL)["result"]
        self.assertFalse(r["isError"], r)
        return r["content"][0]["text"]

    def ask(self):
        return json.loads(self.raw())


class Reading(Base):
    def test_a_healthy_server_has_no_problems(self):
        r = self.ask()
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["containers"], {"running": 1, "not_running": ["old"]})
        self.assertEqual(r["failed_jobs"], 0)
        self.assertEqual(r["reports"], {"backup": {"ok": True, "age_hours": 2.0, "note": "kept"}})
        self.assertEqual(r["adguard"], {"protection": True, "period": "24 hours", "queries": 200, "blocked_percent": 25.0, "average_ms": 35.1})
        self.assertGreater(r["host"]["memory_total_mib"], 0)

    def test_sites_devices_and_unlisted_fields_never_leave(self):
        text = self.raw()
        for hidden in ("private.example", "ads.example", "192.0.2", "never shown", "secret", str(self.dir)):
            self.assertNotIn(hidden, text)

    def test_commands_are_fixed(self):
        self.ask()
        calls = [json.loads(line) for line in (self.dir / "calls").read_text().splitlines()]
        self.assertEqual([c[:3] for c in calls], [["docker", "ps", "-a"], ["systemctl", "--system", "list-units"], ["systemctl", "--user", "list-units"],
                                                  ["client", "api", "adguard"], ["client", "api", "adguard"]])
        self.assertEqual([c[3:5] for c in calls[3:]], [["GET", "/control/status"], ["GET", "/control/stats"]])

    def test_problems_are_listed(self):
        self.write("docker.out", "a\trunning\tUp 1 hour (unhealthy)\nb\trestarting\tRestarting (1) 5 seconds ago\nold\texited\tExited (0) 3 weeks ago\n")
        self.write("systemctl--system", "x.service loaded failed failed X\n")
        self.write("systemctl--user", "y.service loaded failed failed Y\nz.timer loaded failed failed Z\n")
        self.write("status", json.dumps({"protection_enabled": False, "running": True}))
        self.report(at="2020-01-01T00:00:00Z", result="failed", issues=["disk\nwarning"], note=None)
        self.settings.update(disk_percent=1, memory_mib=10 ** 9)
        r = self.ask()
        text = "\n".join(r["problems"])
        for want in ("disk is ", "MiB of memory is free", "container a is unhealthy", "container b is restarting", "container web is missing",
                     "background job x failed", "background job y failed", "background job z.timer failed", "backup: last update was ",
                     "backup: run.result is failed", "backup: disk warning", "AdGuard Home protection is off"):
            self.assertIn(want, text)
        self.assertNotIn("old", text)
        self.assertEqual((r["failed_jobs"], r["reports"]["backup"]["ok"]), (3, False))

    def test_a_long_list_of_problems_is_never_cut_in_silence(self):
        self.write("systemctl--user", "".join(f"job{i:02}.service loaded failed failed\n" for i in range(45)))
        self.settings["quiet_jobs"] = [f"job{i:02}" for i in range(20)]
        self.report(at=time.time(), result="ok", issues=[f"issue {i}" for i in range(23)], note=None)
        r = self.ask()
        jobs = [p for p in r["problems"] if "background" in p]
        self.assertEqual(jobs, [f"background job job{i} failed" for i in range(20, 40)] + ["5 more background jobs failed"])
        self.assertEqual([p for p in r["problems"] if p not in jobs][-2:], ["backup: issue 19", "backup: 3 more"])
        self.assertEqual(r["failed_jobs"], 45)

    def test_a_required_container_that_stopped_is_a_problem(self):
        self.settings["containers"] = ["old"]
        self.assertEqual(self.ask()["problems"], ["container old is exited"])


class Failing(Base):
    def test_one_broken_part_is_reported_and_hides_nothing_else(self):
        for kind, key, want in (("docker", "containers", "containers could not be checked"), ("systemctl", "failed_jobs", "failed_jobs could not be checked"),
                                ("client", "adguard", "adguard could not be checked")):
            self.write(kind + ".mode", "fail")
            text = self.raw()
            r = json.loads(text)
            self.assertEqual(r["problems"], [want])
            self.assertIsNone(r[key])
            self.assertNotIn("secret detail", text)
            self.assertIsNotNone(r["host"])
            self.write(kind + ".mode", "ok")

    def test_a_slow_command_does_not_block_later_ones(self):
        self.addCleanup(setattr, s.Fixed, "seconds", s.Fixed.seconds)
        s.Fixed.seconds = 1
        self.write("docker.mode", "hang")
        began = time.time()
        r = self.ask()
        self.assertLess(time.time() - began, 10)
        self.assertEqual(r["problems"], ["containers could not be checked"])
        self.assertEqual(r["adguard"]["queries"], 200)

    def test_unusable_reports(self):
        path = self.dir / "report.json"
        good = path.read_text()
        want = ["backup: its report could not be read"]
        for text in ("", "[]", "{", good.replace('"note"', '"other"'), good.replace('"issues": []', '"issues": "x"'), good.replace('"kept"', '{"a": 1}'),
                     '{"run": {"at": "2026-01-01T00:00:00", "result": "ok"}, "issues": [], "note": ""}', '{"run": {"at": true, "result": "ok"}, "issues": [], "note": ""}',
                     good + " " * s.MAX_STATE):
            self.write("report.json", text)
            r = self.ask()
            self.assertEqual((r["problems"], r["reports"]), (want, {"backup": None}), text[:80])
        self.write("report.json", good)
        path.chmod(0o666)
        self.assertEqual(self.ask()["problems"], want)
        path.chmod(0o600)
        self.assertEqual(self.ask()["problems"], [])
        path.rename(self.dir / "moved.json")
        path.symlink_to(self.dir / "moved.json")
        self.assertEqual(self.ask()["problems"], want)
        path.unlink()
        os.mkfifo(path, 0o600)
        self.assertEqual(self.ask()["problems"], want)

    def test_a_report_from_the_future_is_a_problem(self):
        self.report(at=time.time() + 7200, result="ok", issues=[], note="")
        self.assertEqual(len(self.ask()["problems"]), 1)

    def test_values_keep_their_type(self):
        self.report(at=time.time(), result=1, issues=[], note="")
        self.settings["reports"][0]["expect"] = {"run.result": [True]}
        self.assertEqual(self.ask()["problems"], ["backup: run.result is 1"])

    def test_arguments_are_refused(self):
        backend = s.Status(self.config(), s.Fixed(), str(self.dir / "docker"), str(self.dir / "systemctl"))
        r = s.Server(backend, s.TOOLS, s.SERVER).handle({**CALL, "params": {**CALL["params"], "arguments": {"path": "/etc/passwd"}}})
        self.assertTrue(r["result"]["isError"])
        self.assertFalse((self.dir / "calls").exists())


class SavedReports(Base):
    """One computer saves its report, another answers from it."""

    def report_file(self, minutes=1, **more):
        checked = datetime.datetime.fromtimestamp(time.time() - 60 * minutes, datetime.timezone.utc).isoformat(timespec="seconds")
        return self.write("saved.json", json.dumps({"checked": checked, "problems": ["disk is 91% full"], "host": {"load": 1}, **more}))

    def setUp(self):
        super().setUp()
        self.pauses = s.Saved.PAUSES
        self.addCleanup(setattr, s.Saved, "PAUSES", self.pauses)
        s.Saved.PAUSES = 0, 0, 0

    def saved(self):
        self.settings = {"title": "Home Server", "saved_report": str(self.dir / "saved.json"), "max_age_minutes": 20}
        c = self.config()
        r = s.Server(s.Saved(s.Fixed(), c.saved, c.minutes, c.title, s.PARTS), s.TOOLS, s.SERVER).handle(CALL)["result"]
        self.assertFalse(r["isError"], r)
        return json.loads(r["content"][0]["text"])

    def test_a_fresh_report_is_passed_on(self):
        self.report_file()
        r = self.saved()
        self.assertEqual((r["problems"], r["host"]), (["disk is 91% full"], {"load": 1}))

    def test_an_old_report_never_looks_healthy(self):
        self.report_file(90, problems=[])
        self.assertEqual(self.saved()["problems"], ["the last report from Home Server is 90 minutes old, so its state now is unknown"])
        self.report_file(-60, problems=[])
        self.assertEqual(len(self.saved()["problems"]), 1)

    def test_a_missing_or_broken_report_never_looks_healthy(self):
        lost = {"checked": None, "problems": ["there is no readable report from Home Server, so its state is unknown"]}
        self.assertEqual(self.saved(), lost)
        for text in ("", "[]", "{}", '{"checked": "soon", "problems": []}', '{"checked": "2026-01-01T00:00:00Z", "problems": "none"}'):
            self.write("saved.json", text)
            self.assertEqual(self.saved(), lost, text)
        self.report_file(extra="x")
        self.assertEqual(self.saved(), lost)
        self.report_file().chmod(0o666)
        self.assertEqual(self.saved(), lost)

    def test_a_hanging_drive_is_given_up(self):
        self.addCleanup(setattr, s.Fixed, "seconds", s.Fixed.seconds)
        s.Fixed.seconds = 6
        tries = []

        class Slow(s.Fixed):
            def execute(self, command):
                tries.append(command)
                return super().execute([sys.executable, "-c", "import time; time.sleep(60)"])
        began = time.time()
        r = s.Saved(Slow(), "/x", 5, "Home Server", s.PARTS).call("server_status", {})
        self.assertIn("no readable report", r["problems"][0])
        self.assertLess(time.time() - began, 15)
        self.assertEqual(len(tries), 1)

    def test_a_first_read_that_fails_is_tried_again(self):
        self.report_file()
        replies = [b"", s.Refused(), (self.dir / "saved.json").read_bytes()]
        s.Saved.PAUSES = self.pauses

        class Flaky:
            def execute(self, command):
                reply = replies.pop(0)
                if isinstance(reply, Exception):
                    raise reply
                return reply
        r = s.Saved(Flaky(), "/x", 5, "Home Server", s.PARTS).call("server_status", {})
        self.assertEqual((r["problems"], replies), (["disk is 91% full"], []))

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_save_and_answer_as_programs(self):
        self.write("one.json", json.dumps({"disk_percent": 100}))
        run = lambda *a: subprocess.run([sys.executable, "-B", str(HERE / "server_status_mcp.py"), *a], capture_output=True, timeout=60).returncode
        self.assertEqual(run("--config", str(self.dir / "one.json"), "--save", str(self.dir / "saved.json")), 0)
        self.assertEqual((self.dir / "saved.json").stat().st_mode & 0o777, 0o600)
        r = self.saved()
        self.assertGreater(r["host"]["memory_total_mib"], 0)
        self.assertNotIn("unknown", " ".join(r["problems"]))
        self.assertEqual(run("--config", str(self.dir / "one.json"), "--save", str(self.dir / "no-drive" / "saved.json")), 1)
        self.assertFalse((self.dir / "no-drive").exists())
        self.assertEqual(run("--config", str(self.dir / "config.json"), "--save", str(self.dir / "again.json")), 2)
        self.assertEqual(run(), 2)

    def test_a_known_failed_job_is_counted_but_not_a_problem(self):
        self.write("systemctl--user", "y.service loaded failed failed Y\nz.service loaded failed failed Z\n")
        self.settings["quiet_jobs"] = ["y"]
        r = self.ask()
        self.assertEqual((r["problems"], r["failed_jobs"]), (["background job z failed"], 2))

    def test_bad_saved_settings(self):
        good = {"title": "Home Server", "saved_report": "/x/saved.json", "max_age_minutes": 20}
        for change in ({"saved_report": "saved.json"}, {"max_age_minutes": 0}, {"max_age_minutes": True}, {"title": ""}, {"containers": []}, {"max_age_minutes": None}):
            self.settings = {**good, **change}
            with self.assertRaises(s.FAILURES, msg=str(change)):
                self.config()


class Settings(Base):
    def test_bad_settings_stop_the_start(self):
        base = json.dumps(self.settings)
        changes = [lambda d: d.update(command="x"), lambda d: d.update(disk_percent=0), lambda d: d.update(disk_percent=True), lambda d: d.update(memory_mib=-1),
                   lambda d: d.update(containers="web"), lambda d: d.update(containers=[""]), lambda d: d.update(quiet_jobs="x"), lambda d: d.update(title=5), lambda d: d["reports"][0].update(extra=1),
                   lambda d: d["reports"][0].update(path="report.json"), lambda d: d["reports"][0].update(max_age_hours=0), lambda d: d["reports"][0].pop("time"),
                   lambda d: d["reports"][0].update(expect={"a": "ok"}), lambda d: d["reports"].append(d["reports"][0]), lambda d: d.update(adguard_client="client")]
        self.config()
        for i, change in enumerate(changes):
            self.settings = json.loads(base)
            change(self.settings)
            with self.assertRaises(s.FAILURES, msg=str(i)):
                self.config()
        self.settings = json.loads(base)
        self.config()
        (self.dir / "config.json").chmod(0o620)
        with self.assertRaises(s.FAILURES):
            s.Config(str(self.dir / "config.json"))
        (self.dir / "client").chmod(0o770)
        with self.assertRaises(s.FAILURES):
            self.config()

    @unittest.skipIf(os.getuid() == 0, "needs a normal user")
    def test_over_stdio(self):
        self.write("config.json", json.dumps({"disk_percent": 100}))
        run = lambda path, given: subprocess.run([sys.executable, "-B", str(HERE / "server_status_mcp.py"), "--config", str(path)], input=given, capture_output=True, timeout=60)
        request = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": {"_meta": META}}) + "\n"
        # Input stays open until the reply arrives, because closing it cancels work.
        p = subprocess.Popen([sys.executable, "-B", str(HERE / "server_status_mcp.py"), "--config", str(self.dir / "config.json")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        p.stdin.write(request.encode())
        p.stdin.flush()
        tools = json.loads(p.stdout.readline())["result"]["tools"]
        p.communicate(timeout=20)
        self.assertEqual([(t["name"], t["annotations"]["readOnlyHint"], t["inputSchema"]["properties"]) for t in tools], [("server_status", True, {})])
        self.assertEqual(p.returncode, 0)
        self.assertEqual(run(self.dir / "missing.json", b"").returncode, 2)


if __name__ == "__main__":
    unittest.main()
