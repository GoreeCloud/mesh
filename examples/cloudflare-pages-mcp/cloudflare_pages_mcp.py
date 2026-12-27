#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Cloudflare Pages status over stateless MCP 2026-07-28 on stdio.

Development only. It runs fixed commands of the operator's own Pages client,
or answers from a report that another computer saved. It has no listener and no
credentials. A client can only name one of the operator's own websites.
"""
import argparse
import datetime
import os
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "opencloud-mcp"), str(HERE.parent / "server-status-mcp")]  # installed copies sit side by side
from opencloud_mcp import Client, Commands, Refused, Server, Stdio, parse  # noqa: E402
from server_status_mcp import FAILURES, Saved, plain, private_file, save_private  # noqa: E402

SERVER = {"name": "goreecloud-mesh-cloudflare-pages", "version": "0.2.0"}
TOOLS = {"pages_status": (
    "Check Cloudflare Pages websites: their addresses, and when each was last deployed and whether it worked. "
    "Build settings and logs are never shown.", {}),
    "site_versions": (
    "Show the last 10 versions of one Cloudflare Pages website, newest first: when each was deployed, whether it worked, "
    "which one is live, and the state of the website's own addresses.", {
        "site": {"type": "string", "description": "Its name in pages_status"}})}
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
PARTS = {"checked", "problems", "sites", "more_sites", "history"}
SHOWN = 10


def check(name, args):
    if type(args) is not dict or set(args) != set(TOOLS[name][1]) or not all(type(v) is str and NAME.fullmatch(v) for v in args.values()):
        raise Refused


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class Pages:
    def __init__(self, client):
        self.client = client

    def call(self, name, args):
        check(name, args)
        if name == "pages_status":
            return self.status()
        return {"checked": now(), "problems": [], "site": args["site"], **self.history(args["site"])}

    def report(self):
        """Everything at once, for another computer that cannot ask Cloudflare itself."""
        d = self.status()
        return {**d, "history": {s["name"]: self.history(s["name"]) for s in d["sites"]}}

    def history(self, site):
        live = parse(self.client.run("project", site))["canonical_deployment"]
        found = parse(self.client.run("deployments", site, "--per-page", str(SHOWN)))
        rows, total = found["items"], found.get("total_count", 0)
        addresses = parse(self.client.run("domains", site))["items"]
        if type(rows) is not list or len(rows) > SHOWN or type(total) is not int or type(addresses) is not list:
            raise Refused
        versions = []
        for r in rows:
            version = {"version": plain(r["id"])[:8], **self.deployment(r), "for": plain(r["environment"])}
            versions.append({**version, "live": True} if live and live["id"] == r["id"] else version)
        return {"addresses": [{"name": plain(a["name"]), "state": plain(a["status"] or "unknown")} for a in addresses[:20]],
                "versions": versions, "older": max(total - len(rows), 0)}

    def status(self):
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
        return {"checked": now(), "problems": problems, "sites": sites, "more_sites": max(total - len(rows), 0)}

    @staticmethod
    def deployment(d):
        if d is None:
            return None
        return {"deployed": plain(d["created_on"])[:16], "result": plain(d["stage"]["status"] or "unknown"), "branch": plain(d["branch"]), "commit": plain(d["commit"])[:7]}


class SavedPages:
    """Both tools from one saved report."""

    def __init__(self, saved):
        self.saved = saved

    def call(self, name, args):
        check(name, args)
        d = self.saved.call(name, {})
        history = d.pop("history", {})
        if name == "pages_status":
            return d
        found = history.get(args["site"])
        if found is None:
            return {"checked": d["checked"], "problems": [*d["problems"], f"the last report has no versions of {args['site']}"], "site": args["site"]}
        return {"checked": d["checked"], "problems": d["problems"], "site": args["site"], **found}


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
            backend = SavedPages(Saved(commands, d["saved_report"], d["max_age_minutes"], "Cloudflare Pages", PARTS))
        else:
            raise Refused
    except FAILURES:
        p.error("the settings file is not acceptable")
    if a.save:
        try:
            save_private(a.save, backend.report())
        except FAILURES:
            p.exit(1, "the report could not be saved\n")
        return
    Stdio(Server(backend, TOOLS, SERVER), commands, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
