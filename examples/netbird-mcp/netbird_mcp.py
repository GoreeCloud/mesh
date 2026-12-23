#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only NetBird device status over stateless MCP 2026-07-28 on stdio.

Development only. It runs one fixed command of the operator's own NetBird
client. It has no listener, no credentials, and no argument that a client can
set.
"""
import argparse
import datetime
import json
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "opencloud-mcp"), str(HERE.parent / "server-status-mcp")]  # installed copies sit side by side
from opencloud_mcp import Client, Refused, Server, Stdio, bounded, parse  # noqa: E402
from server_status_mcp import FAILURES, moment, plain, private_file  # noqa: E402

SERVER = {"name": "goreecloud-mesh-netbird", "version": "0.1.0"}
TOOLS = {"netbird_devices": (
    "Check which NetBird VPN devices are online or offline, and when an offline one was last seen. "
    "Names only the devices its owner listed. Addresses, locations and accounts are never shown.", {})}
MAX_REPLY = 1024 * 1024
MAX_DEVICES = 1000


class NetBird(Client):
    seconds = 25


class Config:
    """Which devices may be named. Unknown or malformed settings stop the start."""

    def __init__(self, path):
        d = parse(private_file(path))
        if type(d) is not dict or not {"client"} <= set(d) <= {"client", "devices", "always_on"}:
            raise Refused
        names = [d.get("devices", []), d.get("always_on", [])]
        for v in names:
            if type(v) is not list or len(v) > 64 or not all(type(x) is str and 0 < len(x) <= 80 for x in v) or len(set(v)) != len(v):
                raise Refused
        self.devices, self.always_on = names
        if not set(self.always_on) <= set(self.devices):
            raise Refused
        self.client = NetBird(d["client"])


class Devices:
    def __init__(self, config):
        self.config = config

    def call(self, name, args):
        if args != {}:
            raise Refused
        with tempfile.TemporaryDirectory(prefix="netbird-mcp-") as temp:
            out = pathlib.Path(temp) / "peers"
            self.config.client.run("list", "peers", "--output", str(out))
            peers = json.loads(bounded(out, MAX_REPLY))
        if type(peers) is not list or len(peers) > MAX_DEVICES:
            raise Refused
        problems, listed, others, waiting = [], [], {"online": 0, "offline": 0}, 0
        for p in peers:
            who, online = p["name"], p["connected"]
            if type(who) is not str or type(online) is not bool:
                raise Refused
            if who not in self.config.devices:
                others["online" if online else "offline"] += 1
                waiting += p["approval_required"] is not False
                continue
            row = {"name": who, "online": online, "system": plain(p["os"]), "netbird": plain(p["version"])}
            if not online:
                seen = datetime.datetime.fromtimestamp(moment(p["last_seen"]), datetime.timezone.utc)
                row["last_seen"] = seen.isoformat(timespec="minutes")
                if who in self.config.always_on:
                    problems.append(f"{who} is offline")
            if p["login_expired"] is not False:
                problems.append(f"{who} needs to sign in to NetBird again")
            if p["approval_required"] is not False:
                problems.append(f"{who} is waiting for approval in NetBird")
            listed.append(row)
        found = {row["name"] for row in listed}
        problems += [f"{who} is not in NetBird" for who in self.config.devices if who not in found]
        if waiting:
            problems.append(f"{waiting} other device{'s wait' if waiting > 1 else ' waits'} for approval in NetBird")
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        listed.sort(key=lambda row: row["name"])
        return {"checked": now, "problems": problems, "devices": listed, "other_devices": others}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", required=True, help="absolute path of a settings file that only you can change")
    a = p.parse_args()
    if os.getuid() == 0:
        p.error("run as a normal user")
    os.umask(0o077)
    try:
        config = Config(a.config)
    except FAILURES:
        p.error("the settings file is not acceptable")
    Stdio(Server(Devices(config), TOOLS, SERVER), config.client, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
