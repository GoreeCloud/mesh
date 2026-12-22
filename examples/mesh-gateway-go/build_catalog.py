#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Rebuild testdata/catalog.json from pinned upstream checkouts. Offline; reads only.

Usage: build_catalog.py GITHUB_MCP_SERVER_DIR MCPPROXY_GO_DIR
"""
import json
import pathlib
import re
import subprocess
import sys

GITHUB = "d4f968c1d28df1696e536d05adeca4b2870bdeaf"
MCPPROXY = "cf9189b0888083b0ed5a8a95b03ea8388c74e918"
HERE = pathlib.Path(__file__).resolve().parent


def pinned(path, want):
    got = subprocess.run(["git", "-C", path, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    if got != want:
        raise SystemExit(f"{path}: expected {want}, found {got}")
    return pathlib.Path(path)


def entry(service, name, description, schema):
    return {"service": service, "name": name, "description": description, "inputSchema": schema}


def main():
    gh, px = pinned(sys.argv[1], GITHUB), pinned(sys.argv[2], MCPPROXY)
    tools = []
    # Only tools that the upstream README documents; feature-flagged variants are left out.
    documented = set(re.findall(r"^- \*\*([a-z_]+)\*\* - ", (gh / "README.md").read_text("utf-8"), re.M))
    for name in sorted(documented):
        snap = gh / "pkg/github/__toolsnaps__" / f"{name}.snap"
        if snap.exists():
            d = json.loads(snap.read_text("utf-8"))
            tools.append(entry("github", d["name"], d["description"], d["inputSchema"]))
    corpus = json.loads((px / "specs/083-discovery-profiler/datasets/corpus_v2.tools.json").read_text("utf-8"))
    for t in corpus["tools"]:
        tools.append(entry(t["server"], t["tool"], t["description"], t["schema"]))
    # First-party definitions, transcribed from Mesh draft PR #61 (gc-opencloud-mcp 0.3.0).
    for name, (description, fields) in json.loads((HERE / "testdata/opencloud.json").read_text("utf-8")).items():
        schema = {"type": "object", "properties": {k: {"type": "string"} for k in fields}, "required": fields, "additionalProperties": False}
        tools.append(entry("opencloud", name, description, schema))
    tools.sort(key=lambda t: (t["service"], t["name"]))
    lines = ",\n".join(json.dumps(t, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for t in tools)
    (HERE / "testdata/catalog.json").write_text("[\n" + lines + "\n]\n", "utf-8")
    print(len(tools), "tools")


if __name__ == "__main__":
    main()
