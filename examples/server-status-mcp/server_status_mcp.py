#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only server status over stateless MCP 2026-07-28 on stdio.

Development only. It runs a few fixed commands and reads the status files that
your own monitors already write. It has no listener, no credentials, and no
argument that a client can set.
"""
import argparse
import datetime
import json
import math
import os
import pathlib
import shutil
import stat
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "opencloud-mcp"))  # installed copies sit side by side
from opencloud_mcp import Commands, Refused, Server, Stdio, bounded, parse, trusted_program  # noqa: E402

SERVER = {"name": "goreecloud-mesh-server-status", "version": "0.1.0"}
ABOUT = ("Check {} health: disk, memory, containers, failed background jobs, backups and AdGuard Home DNS totals. "
         "Problems come first. Visited sites and client devices are never shown.")
TOOLS = {"server_status": (ABOUT.format("server"), {})}
PARTS = {"checked", "problems", "host", "containers", "failed_jobs", "reports", "adguard"}
MAX_STATE = 64 * 1024
MAX_ROWS = 20
FAILURES = (Refused, OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError)


class Fixed(Commands):
    seconds = 10


def plain(value):
    """One short printable line, whatever a program or status file returned."""
    return "".join(c if c.isprintable() else " " for c in str(value))[:80]


def private_file(path, limit=MAX_STATE, secret=False):
    """Read a regular file that only this user can change, without following a link. Nobody else may even read a secret one."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & (0o077 if secret else 0o022):
            raise Refused
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Refused
    return data


def save_private(path, value):
    """Replace a file in one step. Folders are never created, so a missing drive is an error."""
    path = pathlib.Path(path)
    part = path.with_name(path.name + ".part")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(json.dumps(value, ensure_ascii=False).encode() + b"\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def first(problems, before, after=""):
    """The first problems, and how many more there are, so that none is dropped in silence."""
    more = len(problems) - MAX_ROWS
    return problems[:MAX_ROWS] + ([f"{before}{more} more{after}"] if more > 0 else [])


class Saved:
    """Answers from a report that another computer saved. An old or unreadable report is itself a problem."""
    PAUSES = 0, 1, 2  # some file servers fail the first read after a file is replaced

    def __init__(self, commands, path, minutes, title, parts):
        self.commands, self.path, self.minutes, self.title, self.parts = commands, path, minutes, title, parts

    def call(self, name, args):
        if args != {}:
            raise Refused
        began, d = time.monotonic(), None
        for pause in self.PAUSES:
            time.sleep(pause)
            try:
                d, age, problems = self.read()
                break
            except FAILURES:
                if time.monotonic() - began > 5:  # it hangs, so another try would only take longer
                    break
        if d is None:
            return {"checked": None, "problems": [f"there is no readable report from {self.title}, so its state is unknown"]}
        if not -5 <= age <= self.minutes:
            problems.insert(0, f"the last report from {self.title} is {age:.0f} minutes old, so its state now is unknown")
        return {**d, "problems": problems}

    def read(self):
        # A child reads the file, because a network folder can hang and a child can be stopped.
        d = parse(self.commands.execute([sys.executable, "-B", str(pathlib.Path(__file__).resolve()), "--print", self.path]))
        if type(d) is not dict or not {"checked", "problems"} <= set(d) <= self.parts or type(d["problems"]) is not list:
            raise Refused
        return d, (time.time() - moment(d["checked"])) / 60, [plain(p) for p in d["problems"]]


def pick(value, path):
    for part in path.split("."):
        value = value[part]
    return value


def simple(value):
    return value is None or type(value) in (bool, int, float, str)


def moment(value):
    """Seconds since 1970, from a number or an ISO 8601 time with a zone."""
    if type(value) in (int, float) and math.isfinite(value):
        return value
    when = datetime.datetime.fromisoformat(value)
    if when.tzinfo is None:
        raise ValueError
    return when.timestamp()


class Config:
    """What to check, chosen by the operator. Unknown or malformed settings stop the start."""
    KEYS = {"title", "disk_percent", "memory_mib", "containers", "quiet_jobs", "reports", "adguard_client"}
    SAVED = {"title", "saved_report", "max_age_minutes"}
    REPORT = {"name", "path", "time", "max_age_hours", "expect", "empty", "show"}

    def __init__(self, path):
        d = parse(private_file(path))
        texts = lambda v: type(v) is list and len(v) <= 64 and all(type(x) is str and 0 < len(x) <= 200 for x in v)
        if type(d) is not dict or not texts([d.get("title", "server")]):
            raise Refused
        self.title = d.get("title", "server")
        self.saved, self.minutes = d.get("saved_report"), d.get("max_age_minutes")
        if self.saved is not None:
            if set(d) != self.SAVED or not texts([self.saved]) or not os.path.isabs(self.saved) or type(self.minutes) is not int or not 0 < self.minutes <= 10080:
                raise Refused
            return
        if set(d) - self.KEYS:
            raise Refused
        self.disk = d.get("disk_percent", 85)
        self.memory = d.get("memory_mib", 512)
        self.containers = d.get("containers", [])
        self.quiet = d.get("quiet_jobs", [])
        self.reports = d.get("reports", [])
        self.adguard = trusted_program(d["adguard_client"]) if "adguard_client" in d else None
        if type(self.disk) is not int or not 1 <= self.disk <= 100 or type(self.memory) is not int or self.memory < 0:
            raise Refused
        if not texts(self.containers) or not texts(self.quiet) or type(self.reports) is not list or len(self.reports) > 32:
            raise Refused
        for r in self.reports:
            if type(r) is not dict or set(r) - self.REPORT or not {"name", "path", "time", "max_age_hours"} <= set(r):
                raise Refused
            if not texts([r["name"], r["path"], r["time"]]) or not os.path.isabs(r["path"]):
                raise Refused
            if type(r["max_age_hours"]) not in (int, float) or not 0 < r["max_age_hours"] < 10000:
                raise Refused
            if not texts(r.get("empty", [])) or not texts(r.get("show", [])) or type(r.get("expect", {})) is not dict:
                raise Refused
            for allowed in r.get("expect", {}).values():
                if type(allowed) is not list or not allowed or not all(simple(x) for x in allowed):
                    raise Refused
        if len({r["name"] for r in self.reports}) != len(self.reports):
            raise Refused


class Status:
    def __init__(self, config, commands, docker="/usr/bin/docker", systemctl="/usr/bin/systemctl"):
        self.config, self.commands, self.docker, self.systemctl = config, commands, docker, systemctl
        commands.env["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"  # systemctl --user needs it

    def call(self, name, args):
        if args != {}:
            raise Refused
        problems, out = [], {}
        parts = [("host", self.host), ("containers", self.boxes), ("failed_jobs", self.jobs)]
        if self.config.reports:
            parts.append(("reports", self.reports))
        if self.config.adguard:
            parts.append(("adguard", self.adguard))
        for key, check in parts:
            found = []
            try:
                out[key] = check(found)
            except FAILURES:  # one broken part must not hide the others
                found, out[key] = [f"{key} could not be checked"], None
            problems += found
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        return {"checked": now, "problems": problems, **out}

    def host(self, problems):
        disk = shutil.disk_usage("/")
        used = math.ceil(100 * disk.used / (disk.used + disk.free))  # as df counts it
        memory = {}
        for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
            key, _, value = line.partition(":")
            memory[key] = int(value.split()[0]) // 1024
        free = memory["MemAvailable"]
        if used >= self.config.disk:
            problems.append(f"disk is {used}% full")
        if free < self.config.memory:
            problems.append(f"only {free} MiB of memory is free")
        up = float(pathlib.Path("/proc/uptime").read_text().split()[0])
        return {"disk_used_percent": used, "disk_free_gib": disk.free >> 30, "memory_free_mib": free,
                "memory_total_mib": memory["MemTotal"], "load": round(os.getloadavg()[1], 2),
                "cpus": os.cpu_count(), "up_days": round(up / 86400, 1)}

    def boxes(self, problems):
        out = self.commands.execute([self.docker, "ps", "-a", "--no-trunc", "--format", "{{.Names}}\t{{.State}}\t{{.Status}}"])
        rows = [line.split("\t") for line in out.decode().splitlines()]
        if any(len(r) != 3 for r in rows):
            raise Refused
        state = {name: what for name, what, _ in rows}
        for name, what, text in rows:
            if "(unhealthy)" in text or what in ("restarting", "dead"):
                problems.append(f"container {plain(name)} is {'unhealthy' if '(unhealthy)' in text else plain(what)}")
        for name in self.config.containers:
            if state.get(name) not in ("running", "restarting", "dead"):
                problems.append(f"container {plain(name)} is {plain(state.get(name, 'missing'))}")
        stopped = sorted(plain(n) for n, what in state.items() if what != "running")
        return {"running": sum(what == "running" for what in state.values()), "not_running": stopped[:MAX_ROWS]}

    def jobs(self, problems):
        failed = []
        for scope in ("--system", "--user"):
            out = self.commands.execute([self.systemctl, scope, "list-units", "--state=failed", "--plain", "--no-legend", "--no-pager", "--full"])
            failed += [plain(line.split()[0].removesuffix(".service")) for line in out.decode().splitlines() if line.strip()]
        problems += first([f"background job {name} failed" for name in failed if name not in self.config.quiet], "", " background jobs failed")
        return len(failed)

    def reports(self, problems):
        return {r["name"]: self.report(r, problems) for r in self.config.reports}

    def report(self, r, problems):
        name = r["name"]
        try:
            d = parse(private_file(r["path"]))
            age = (time.time() - moment(pick(d, r["time"]))) / 3600
            shown = {key: pick(d, key) for key in r.get("show", [])}
            if not all(simple(v) for v in shown.values()):
                raise Refused
            found = []
            if not -0.1 <= age <= r["max_age_hours"]:
                found.append(f"{name}: last update was {age:.0f} hours ago")
            for key, allowed in r.get("expect", {}).items():
                value = pick(d, key)
                if not any(type(value) is type(a) and value == a for a in allowed):
                    found.append(f"{name}: {key} is {plain(value) if simple(value) else 'not as expected'}")
            for key in r.get("empty", []):
                rows = pick(d, key)
                if type(rows) is not list:
                    raise Refused
                found += first([f"{name}: {plain(row)}" for row in rows], f"{name}: ")
        except FAILURES:
            problems.append(f"{name}: its report could not be read")
            return None
        problems += found
        return {"ok": not found, "age_hours": round(max(age, 0), 1), **{k: plain(v) if type(v) is str else v for k, v in shown.items()}}

    def adguard(self, problems):
        with tempfile.TemporaryDirectory(prefix="server-status-") as temp:
            replies = []
            for name in ("status", "stats"):
                out = pathlib.Path(temp) / name
                self.commands.execute([self.config.adguard, "api", "adguard", "GET", f"/control/{name}", "--output", str(out)])
                replies.append(json.loads(bounded(out, 1024 * 1024)))
        now, stats = replies
        on, total, blocked = now["protection_enabled"], stats["num_dns_queries"], stats["num_blocked_filtering"]
        if type(on) is not bool or type(total) is not int or type(blocked) is not int or type(stats["dns_queries"]) is not list:
            raise Refused
        if not on or now["running"] is not True:
            problems.append("AdGuard Home protection is off" if not on else "AdGuard Home DNS is not running")
        # Totals only. The same reply lists sites and devices, which are dropped here.
        return {"protection": on, "period": f"{len(stats['dns_queries'])} {plain(stats['time_units'])}", "queries": total,
                "blocked_percent": round(100 * blocked / total, 1) if total else 0, "average_ms": round(1000 * float(stats["avg_processing_time"]), 1)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", help="absolute path of a settings file that only you can change")
    p.add_argument("--save", metavar="FILE", help="check once, save the report to this file and stop")
    p.add_argument("--print", metavar="FILE", help=argparse.SUPPRESS)  # used by Saved
    a = p.parse_args()
    if os.getuid() == 0:
        p.error("run as a normal user")
    os.umask(0o077)
    if a.print:
        try:
            sys.stdout.buffer.write(private_file(a.print))
        except FAILURES:
            sys.exit(1)
        return
    if not a.config:
        p.error("--config is needed")
    try:
        config = Config(a.config)
    except FAILURES:
        p.error("the settings file is not acceptable")
    commands = Fixed()
    if a.save:
        if config.saved:
            p.error("a saved report cannot be saved again")
        try:
            save_private(a.save, Status(config, commands).call("server_status", {}))
        except FAILURES:
            p.exit(1, "the report could not be saved\n")
        return
    backend = Saved(commands, config.saved, config.minutes, config.title, PARTS) if config.saved else Status(config, commands)
    tools = {"server_status": (ABOUT.format(config.title), {})}
    Stdio(Server(backend, tools, SERVER), commands, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
