#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Porkbun domain status over stateless MCP 2026-07-28 on stdio.

Development only. It makes three fixed reads for one domain. It has no listener
and no argument that a client can set.
"""
import argparse
import collections
import datetime
import json
import os
import pathlib
import re
import ssl
import sys
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "opencloud-mcp"), str(HERE.parent / "server-status-mcp")]  # installed copies sit side by side
from opencloud_mcp import Commands, Refused, Server, Stdio, parse  # noqa: E402
from server_status_mcp import FAILURES, plain, private_file  # noqa: E402

SERVER = {"name": "goreecloud-mesh-porkbun", "version": "0.1.0"}
TOOLS = {"domain_status": (
    "Check the owner's domain name: when it expires, whether it renews by itself, its lock, its name servers, "
    "and how many DNS records it has. Record contents are never shown.", {})}
BASE = "https://api.porkbun.com/api/json/v3"
MAX_REPLY = 1024 * 1024


class Stay(urllib.request.HTTPRedirectHandler):
    """The keys go to one address only."""

    def redirect_request(self, *_):
        raise Refused


def fetch(path, keys):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request = urllib.request.Request(BASE + path, method="GET", headers={"X-API-Key": keys[0], "X-Secret-API-Key": keys[1], "Accept": "application/json"})
    with opener.open(request, timeout=12) as r:
        data = r.read(MAX_REPLY + 1)
    if len(data) > MAX_REPLY:
        raise Refused
    return data


class Config:
    def __init__(self, path):
        d = parse(private_file(path))
        if type(d) is not dict or not {"domain", "keys_file"} <= set(d) <= {"domain", "keys_file", "warn_days"}:
            raise Refused
        self.domain, self.keys_file, self.days = d["domain"], d["keys_file"], d.get("warn_days", 30)
        if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", self.domain) or not os.path.isabs(self.keys_file):
            raise Refused
        if type(self.days) is not int or not 0 < self.days <= 365:
            raise Refused
        self.keys()

    def keys(self):
        d = parse(private_file(self.keys_file, secret=True))
        found = d["api_key"], d["secret_api_key"]
        if not all(type(k) is str and re.fullmatch(r"[A-Za-z0-9_]{20,200}", k) for k in found):
            raise Refused
        return found


class Domain:
    def __init__(self, config, fetch=fetch):
        self.config, self.fetch = config, fetch

    def read(self, path):
        d = parse(self.fetch(path + self.config.domain, self.config.keys()))
        if type(d) is not dict or d.get("status") != "SUCCESS":
            raise Refused
        return d

    def call(self, name, args):
        if args != {}:
            raise Refused
        d = self.read("/domain/get/")["domain"]
        if d["domain"] != self.config.domain:
            raise Refused
        flags = {k: d[k] for k in ("autoRenew", "securityLock", "whoisPrivacy")}
        if not all(v in (0, 1, "0", "1") for v in flags.values()):
            raise Refused
        renews, locked, private = (int(v) == 1 for v in flags.values())
        expires = datetime.datetime.strptime(d["expireDate"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc)
        now = datetime.datetime.now(datetime.timezone.utc)
        left = (expires - now).days
        servers = sorted(plain(s) for s in self.read("/domain/getNs/")["ns"])
        kinds = collections.Counter(plain(r["type"]) for r in self.read("/dns/retrieve/")["records"])
        problems = []
        if d["status"] != "ACTIVE":
            problems.append(f"the domain is {plain(d['status'])}, not active")
        if left < self.config.days:
            problems.append(f"the domain expires in {left} days" + ("" if renews else " and will not renew by itself"))
        elif not renews:
            problems.append("the domain will not renew by itself")
        if not locked:
            problems.append("the domain is not locked against transfer")
        return {"checked": now.isoformat(timespec="seconds"), "problems": problems, "domain": self.config.domain, "expires": expires.date().isoformat(), "days_left": left,
                "renews_itself": renews, "locked": locked, "owner_details_hidden": private, "name_servers": servers, "dns_records": dict(sorted(kinds.items()))}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", help="absolute path of a settings file that only you can change")
    p.add_argument("--once", action="store_true", help=argparse.SUPPRESS)  # used by Child
    a = p.parse_args()
    if os.getuid() == 0 or not a.config:
        p.error("run as a normal user with --config")
    os.umask(0o077)
    try:
        config = Config(a.config)
    except FAILURES:
        p.error("the settings file is not acceptable")
    if a.once:
        try:
            print(json.dumps(Domain(config).call("domain_status", {})))
        except FAILURES:
            sys.exit(1)
        return
    commands = Commands()
    commands.seconds = 45
    Stdio(Server(Child(commands, a.config), TOOLS, SERVER), commands, sys.stdin.buffer, sys.stdout.buffer).serve()


class Child:
    """Reads in a separate process, so that a cancelled or slow call can be stopped."""

    def __init__(self, commands, config):
        self.commands, self.config = commands, config

    def call(self, name, args):
        if args != {}:
            raise Refused
        return parse(self.commands.execute([sys.executable, "-B", str(pathlib.Path(__file__).resolve()), "--config", self.config, "--once"]))


if __name__ == "__main__":
    main()
