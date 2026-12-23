#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Cloudflare Pages status over stateless MCP 2026-07-28 on stdio.

Development only. It runs one fixed command of the operator's own Pages client,
or answers from a report that another computer saved. It has no listener, no
credentials, and no argument that a client can set.
"""
import argparse
import datetime
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "opencloud-mcp"), str(HERE.parent / "server-status-mcp")]  # installed copies sit side by side
from opencloud_mcp import Client, Commands, Refused, Server, Stdio, parse  # noqa: E402
from server_status_mcp import FAILURES, Saved, plain, private_file, save_private  # noqa: E402

SERVER = {"name": "goreecloud-mesh-cloudflare-pages", "version": "0.1.0"}
TOOLS = {"pages_status": (
    "Check Cloudflare Pages websites: their addresses, and when each was last deployed and whether it worked. "
    "Build settings and logs are never shown.", {})}
PARTS = {"checked", "problems", "sites", "more_sites"}


class Pages:
    def __init__(self, client):
        self.client = client

    def call(self, name, args):
        if args != {}:
            raise Refused
        d = parse(self.client.run("projects", "--per-page", "10"))
        rows, total = d["items"], d.get("total_count", 0)
        if type(rows) is not list or type(total) is not int:
            raise Refused
        problems, sites = [], []
        for p in rows:
            site = {"name": plain(p["name"]), "addresses": [plain(x) for x in p["domains"]][:20], "live": self.deployment(p["canonical_deployment"])}
            newest = self.deployment(p["latest_deployment"])
            if newest and newest != site["live"]:
                site["newest"] = newest
            if newest and newest["result"] in ("failure", "unknown"):
                problems.append(f"the newest deployment of {site['name']} did not succeed")
            if site["live"] is None:
                problems.append(f"{site['name']} has no live version")
            sites.append(site)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        return {"checked": now, "problems": problems, "sites": sites, "more_sites": max(total - len(rows), 0)}

    @staticmethod
    def deployment(d):
        if d is None:
            return None
        return {"deployed": plain(d["created_on"])[:16], "result": plain(d["stage"]["status"] or "unknown"), "branch": plain(d["branch"]), "commit": plain(d["commit"])[:7]}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", required=True, help="absolute path of a settings file that only you can change")
    p.add_argument("--save", metavar="FILE", help="check once, save the report to this file and stop")
    a = p.parse_args()
    if os.getuid() == 0:
        p.error("run as a normal user")
    os.umask(0o077)
    try:
        d = parse(private_file(a.config))
        if type(d) is dict and set(d) == {"client"}:
            commands = Client(d["client"])
            backend = Pages(commands)
        elif type(d) is dict and set(d) == {"saved_report", "max_age_minutes"} and not a.save:
            if not os.path.isabs(d["saved_report"]) or type(d["max_age_minutes"]) is not int or not 0 < d["max_age_minutes"] <= 10080:
                raise Refused
            commands = Commands()
            commands.seconds = 10
            backend = Saved(commands, d["saved_report"], d["max_age_minutes"], "Cloudflare Pages", PARTS)
        else:
            raise Refused
    except FAILURES:
        p.error("the settings file is not acceptable")
    if a.save:
        try:
            save_private(a.save, backend.call("pages_status", {}))
        except FAILURES:
            p.exit(1, "the report could not be saved\n")
        return
    Stdio(Server(backend, TOOLS, SERVER), commands, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
