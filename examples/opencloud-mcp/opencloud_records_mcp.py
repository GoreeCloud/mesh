#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Create and edit Markdown records in OpenCloud, over stateless MCP 2026-07-28 on stdio.

Development only. It is a separate program, so the reading adapter stays unable
to write. It works only below the folders that the operator names, never deletes,
moves or renames, and saves a private copy before every edit.
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import stat
import sys
import tempfile
import time

import opencloud_mcp as base
from opencloud_mcp import Refused, bounded, relative

SERVER = {"name": "goreecloud-mesh-opencloud-records", "version": "0.1.0"}
DRIVE = {"name": "goreecloud-mesh-drive-records", "version": "0.1.0"}
MAX_EDITS = 20
PATH = {"type": "string", "description": "Markdown file below a permitted folder"}
TOOLS = {
    "record_create": ("Create a new Markdown record in an existing folder. Refuses if the file exists.",
                      {"path": PATH, "text": {"type": "string", "description": "The whole file"}}),
    "record_edit": ("Edit one Markdown record by replacing exact text. Saves a private backup first. Refuses if the file changed since you read it.",
                    {"path": PATH, "sha256": {"type": "string", "description": "Of the version you read, from opencloud_stat"},
                     "edits": {"type": "array", "minItems": 1, "maxItems": MAX_EDITS, "description": "Applied in order. Each old text must occur exactly once",
                               "items": {"type": "object", "properties": {"old": {"type": "string"}, "new": {"type": "string"}},
                                         "required": ["old", "new"], "additionalProperties": False}}}),
}
# Every record is readable through Mesh at once, so a pasted credential must not get in.
SECRETS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}"
    r"|sk-[A-Za-z0-9_-]{24,}|xox[abprs]-[A-Za-z0-9-]{16,}|eyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,})")


class Explained(Exception):
    """A refusal before any write, with a reason that is safe to show."""


def clean(text):
    data = text.encode("utf-8")
    if not data or len(data) > base.MAX_FILE:
        raise Explained("The file would be empty or over 1 MiB.")
    if any(ord(c) < 32 and c not in "\n\t" or ord(c) == 127 for c in text):
        raise Explained("The text holds control characters.")
    return data


class Records:
    def __init__(self, client, root, trees, backups, space=None):
        self.reader = base.Drive(client, space, trees=trees) if space else base.OpenCloud(client, root, trees=trees)
        self.client = client
        self.backups = pathlib.Path(backups)
        info = self.backups.lstat()
        if not self.backups.is_absolute() or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise Refused

    def call(self, name, args):
        try:
            if type(args) is not dict or set(args) != set(TOOLS[name][1]) or type(args["path"]) is not str:
                raise Explained("The arguments are not valid.")
            if not self.reader.may_read(relative(args["path"])):
                raise Explained("That path is not below a permitted folder, or is not a Markdown file.")
            with tempfile.TemporaryDirectory(prefix="opencloud-records-") as temp:
                return getattr(self, name)(pathlib.Path(temp), **args)
        except Explained as e:
            return {"status": "refused", "reason": str(e), "changed": False}
        except (Refused, OSError, ValueError, KeyError, TypeError):
            return {"status": "refused", "reason": "Denied or failed before anything was sent.", "changed": False}

    def write(self, work, action, location, data, *more):
        """After this starts, a failure no longer proves that nothing happened."""
        source = work / "input"
        source.write_bytes(data)
        try:
            self.client.run("transfer", self.reader.service, action, "--path", location, "--input", str(source), "--confirm-write", *more)
            check = work / "after"
            check.mkdir(mode=0o700)
            meta, now = self.reader.snapshot_at(check, location)
            if now == data:
                return {"status": "saved", "changed": True, **meta}
        except (Refused, OSError, ValueError, KeyError, TypeError):
            pass
        return {"status": "unknown", "reason": "It may or may not have been saved. Read the file before you try again.", "changed": None}

    def record_create(self, work, path, text):
        if type(text) is not str:
            raise Explained("The arguments are not valid.")
        data = clean(text)
        if SECRETS.search(text):
            raise Explained("The text looks like it holds a key or token.")
        folder, _, name = path.rpartition("/")
        entries = self.reader.listing(work, folder)["entries"]
        if any(e["name"].casefold() == name.casefold() for e in entries):
            raise Explained("A file or folder with that name exists. Use record_edit.")
        # The server ignores a create-only condition, so the client checks again just before it sends.
        return self.write(work, "upload", self.reader.location(self.fresh(work), path), data, "--accept-nonatomic-create")

    def record_edit(self, work, path, sha256, edits):
        if type(sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", sha256) or type(edits) is not list or not 1 <= len(edits) <= MAX_EDITS:
            raise Explained("The arguments are not valid.")
        location = self.reader.location(work, path)
        meta, before = self.reader.snapshot_at(work, location)
        if meta["sha256"] != sha256:
            raise Explained("The file changed since you read it. Read it again.")
        text = before.decode("utf-8")
        for i, edit in enumerate(edits, 1):
            if type(edit) is not dict or set(edit) != {"old", "new"} or type(edit["old"]) is not str or type(edit["new"]) is not str or not edit["old"]:
                raise Explained("The arguments are not valid.")
            found = text.count(edit["old"])
            if found != 1:
                raise Explained(f"The old text of edit {i} occurs {found} times. It must occur exactly once.")
            if SECRETS.search(edit["new"]):
                raise Explained("The text looks like it holds a key or token.")
            text = text.replace(edit["old"], edit["new"])
        data = clean(text)
        if data == before:
            raise Explained("The edits change nothing.")
        keep = pathlib.Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%dT%H%M%SZ-", time.gmtime()), dir=self.backups))
        (keep / "path").write_text(path + "\n", encoding="utf-8")
        # The server compares the revision and writes in one step, so a change by someone else is never overwritten.
        result = self.write(work, "replace", location, data, "--backup", str(keep / "original"),
                            "--expected-etag", meta["etag"], "--expected-id", meta["file_id"])
        if result["status"] == "saved":
            try:
                if hashlib.sha256(bounded(keep / "original", base.MAX_FILE)).hexdigest() != sha256:
                    raise Refused
            except (Refused, OSError):
                return {**result, "warning": "Saved, but the backup could not be confirmed."}
        return {**result, "backup": keep.name}

    @staticmethod
    def fresh(work):
        place = work / "again"
        place.mkdir(mode=0o700)
        return place


class Server(base.Server):
    """Marks these tools as changing things, and marks a refusal as an error."""

    def handle(self, request):
        reply = super().handle(request)
        result = (reply or {}).get("result", {})
        for tool in result.get("tools", []):
            tool["annotations"] = {"readOnlyHint": False, "destructiveHint": tool["name"] != "record_create", "idempotentHint": False, "openWorldHint": False}
        if "content" in result:
            text = result["content"][0]["text"]
            if text == base.DENIED:  # an unexpected fault: say nothing that is not known
                result["content"][0]["text"] = "Failed. Read the file before you try again."
            else:
                result["isError"] = json.loads(text)["status"] != "saved"
        return reply


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--client", required=True, help="absolute path of your OpenCloud command-line client")
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument("--root", help="top folder in your personal space; nothing outside it can be reached")
    where.add_argument("--space", help="ID of one GoreeCloud Drive that its owner let your client into")
    p.add_argument("--write-tree", action="append", default=[], help="folder to create and edit Markdown files in, at any depth; repeatable, never the root")
    p.add_argument("--backups", required=True, help="absolute path of an existing folder that only you can open; the earlier versions go there")
    a = p.parse_args()
    if os.getuid() == 0 or not 1 <= len(a.write_tree) <= 8:
        p.error("run as a normal user with 1 to 8 folders")
    os.umask(0o077)
    try:
        client = base.Client(a.client)
        records = Records(client, a.root, a.write_tree, a.backups, a.space)
    except (Refused, OSError):
        p.error("the client, root, folder or backup folder is not acceptable")
    server = Server(records, base.named_drive(TOOLS), DRIVE) if a.space else Server(records, TOOLS, SERVER)
    base.Stdio(server, client, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
