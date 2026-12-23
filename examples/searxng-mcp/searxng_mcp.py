#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Web search through the operator's own SearXNG, over stateless MCP 2026-07-28 on stdio.

Development only. It runs one fixed command of the operator's own search client.
It has no listener and no credentials.
"""
import argparse
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "opencloud-mcp"), str(HERE.parent / "server-status-mcp")]  # installed copies sit side by side
from opencloud_mcp import Client, Refused, Server, Stdio, bounded, parse  # noqa: E402
from server_status_mcp import FAILURES, private_file  # noqa: E402

SERVER = {"name": "goreecloud-mesh-searxng", "version": "0.1.0"}
TOOLS = {"web_search": (
    "Search the web through the owner's private SearXNG. Returns titles, addresses and short extracts. "
    "The words go to outside search engines, so never include private details.",
    {"query": {"type": "string", "description": "Up to 200 characters"}})}
MAX_REPLY = 2 * 1024 * 1024
RESULTS = 8


def short(value, limit):
    """One printable line of at most limit characters."""
    text = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


class Search:
    def __init__(self, client):
        self.client = client

    def call(self, name, args):
        if type(args) is not dict or set(args) != {"query"} or type(args["query"]) is not str:
            raise Refused
        query = args["query"].strip()
        if not 0 < len(query) <= 200 or not query.isprintable():
            raise Refused
        with tempfile.TemporaryDirectory(prefix="searxng-mcp-") as temp:
            words, out = pathlib.Path(temp) / "query", pathlib.Path(temp) / "reply"
            fd = os.open(words, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(query.encode())
            # The words travel in a private file, never on the command line.
            self.client.run("search", "searxng", "--query-file", str(words), "--output", str(out), "--confirm-upstream")
            d = parse(bounded(out, MAX_REPLY))
        rows, seen = [], set()
        for r in d["results"]:
            url = r["url"]
            if type(url) is not str or not url.startswith(("https://", "http://")) or len(url) > 500 or not url.isprintable() or url in seen:
                continue
            seen.add(url)
            rows.append({"title": short(r["title"] or "", 120), "url": url, "text": short(r.get("content") or "", 240)})
            if len(rows) == RESULTS:
                break
        silent = len(d.get("unresponsive_engines") or [])
        return {"results": rows, **({"note": f"{silent} search engines did not answer"} if silent else {})}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", required=True, help="absolute path of a settings file that only you can change")
    a = p.parse_args()
    if os.getuid() == 0:
        p.error("run as a normal user")
    os.umask(0o077)
    try:
        d = parse(private_file(a.config))
        if type(d) is not dict or set(d) != {"client"}:
            raise Refused
        client = Client(d["client"])
    except FAILURES:
        p.error("the settings file is not acceptable")
    Stdio(Server(Search(client), TOOLS, SERVER, open_world=True), client, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
