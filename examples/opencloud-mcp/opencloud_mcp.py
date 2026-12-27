#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only OpenCloud tools over stateless MCP 2026-07-28 on stdio.

Development only. The operator starts it with exact paths and their own
OpenCloud command-line client. It has no listener, credentials or write tools.
"""
import argparse
import collections
import hashlib
import json
import os
import pathlib
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading

VERSION = "2026-07-28"
SERVER = {"name": "goreecloud-mesh-opencloud", "version": "0.5.0"}
META = "io.modelcontextprotocol/"
MAX_FRAME = 64 * 1024
MAX_FILE = 1024 * 1024
MAX_LISTING = 32 * 1024
MAX_CLI_OUTPUT = 64 * 1024
PAGE_CHARS = 4096
MAX_WAITING = 8
CLI_SECONDS = 60
DENIED = "Denied, failed or changed. Nothing was modified."

PATH = {"type": "string", "description": "Exact permitted path"}
REVISION = {
    "etag": {"type": "string", "description": "From opencloud_stat"},
    "file_id": {"type": "string", "description": "From opencloud_stat"},
}
TOOLS = {
    "opencloud_allowed_paths": ("List the exact files and folders this session may read.", {}),
    "opencloud_list_directory": ("List the names in one permitted folder. This does not permit reading them.",
                                 {"directory": {"type": "string", "description": "Exact permitted folder, or . for the root"}}),
    "opencloud_read": ("Read one permitted text file of up to 1 MiB.", {"path": PATH}),
    "opencloud_read_page": ("Read up to 4,096 characters of a larger permitted text file from an offset.",
                            {"path": PATH, "offset": {"type": "integer", "minimum": 0}, **REVISION}),
    "opencloud_stat": ("Get the revision, size and character count of a permitted text file of up to 1 MiB.", {"path": PATH}),
}


class Refused(Exception):
    """Any denied, failed or uncertain operation. Details never leave the process."""


def tool_list(tools=TOOLS, open_world=False):
    return [{
        "name": name,
        "description": text,
        "inputSchema": {"type": "object", "properties": fields, "required": [k for k, v in fields.items() if "default" not in v], "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": open_world},
    } for name, (text, fields) in sorted(tools.items())]


def relative(path):
    """Accept only a plain relative path with no tricks for the URL or file layer."""
    if type(path) is not str or not 0 < len(path) <= 512 or any(ord(c) < 32 or ord(c) == 127 or c in "\\%?#" for c in path):
        raise Refused
    if any(part in ("", ".", "..") or part.strip() != part for part in path.split("/")):
        raise Refused
    return path


def folder(path):
    return "." if path == "." else relative(path)


def trusted_program(path):
    """The client must be a real file that only this user can change."""
    path = pathlib.Path(path)
    try:
        info = path.lstat()
        same = path.is_absolute() and path.resolve(strict=True) == path
    except OSError:
        raise Refused from None
    if not same or not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022 or not info.st_mode & 0o100:
        raise Refused
    return str(path)


class Commands:
    """Runs one child at a time. Cancel kills its process group."""
    seconds = CLI_SECONDS

    def __init__(self):
        self.env = {"HOME": str(pathlib.Path.home()), "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
        self.lock = threading.Lock()
        self.child = None
        self.cancelled = False

    def begin(self):
        with self.lock:
            self.cancelled = False

    def cancel(self):
        with self.lock:
            self.cancelled = True
            self.kill()

    def kill(self):
        """Call with the lock held."""
        if self.child is not None and self.child.poll() is None:
            try:
                os.killpg(self.child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def execute(self, command):
        with self.lock:
            if self.cancelled:
                raise Refused
            # A temporary file keeps an unexpectedly large reply out of memory.
            out = tempfile.TemporaryFile()
            try:
                self.child = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL,
                    start_new_session=True, cwd="/", env=self.env)
            except OSError:
                out.close()
                raise Refused from None
        with out:
            try:
                code = self.child.wait(self.seconds)
            except subprocess.TimeoutExpired:
                with self.lock:
                    self.kill()
                self.child.wait()
                raise Refused from None
            finally:
                with self.lock:
                    self.child = None
            if code != 0 or self.cancelled:
                raise Refused
            out.seek(0)
            data = out.read(MAX_CLI_OUTPUT + 1)
        if len(data) > MAX_CLI_OUTPUT:
            raise Refused
        return data


class Client(Commands):
    """Runs the operator's own client."""

    def __init__(self, program):
        super().__init__()
        self.program = trusted_program(program)

    def run(self, *args):
        return self.execute([self.program, *args])


def bounded(path, limit):
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Refused
    return data


class OpenCloud:
    service = "opencloud"  # the name that the client knows the store by

    def __init__(self, client, root, paths=(), directories=(), trees=()):
        self.client = client
        self.root = relative(root)
        if "/" in self.root:
            raise Refused
        self.paths = frozenset(relative(p) for p in paths)
        self.directories = frozenset(folder(d) for d in directories)
        self.trees = frozenset(relative(t) for t in trees)  # never the root itself

    def may_list(self, path):
        return path in self.directories or any(path == t or path.startswith(t + "/") for t in self.trees)

    def may_read(self, path):
        """A tree opens only the Markdown files below it. Anything else needs an exact path."""
        return path in self.paths or path.endswith(".md") and any(path.startswith(t + "/") for t in self.trees)

    def call(self, name, args):
        self.check(name, args)
        if name == "opencloud_allowed_paths":
            trees = {"all_markdown_below": sorted(self.trees)} if self.trees else {}
            return {"files": sorted(self.paths), "folders": sorted(self.directories), **trees}
        with tempfile.TemporaryDirectory(prefix="opencloud-mcp-") as temp:
            work = pathlib.Path(temp)
            if name == "opencloud_list_directory":
                return self.listing(work, args["directory"])
            meta, data = self.snapshot(work, args["path"])
        text = data.decode("utf-8")
        if name == "opencloud_read":
            return {**meta, "text": text}
        if name == "opencloud_stat":
            return {**meta, "characters": len(text)}
        if meta["etag"] != args["etag"] or meta["file_id"] != args["file_id"] or args["offset"] > len(text):
            raise Refused
        start = args["offset"]
        end = min(start + PAGE_CHARS, len(text))
        return {**meta, "characters": len(text), "offset": start, "next_offset": end if end < len(text) else None, "text": text[start:end]}

    def check(self, name, args):
        """Everything is validated and permitted before the client is started."""
        fields = TOOLS[name][1]
        if type(args) is not dict or set(args) != set(fields):
            raise Refused
        for key, value in args.items():
            if type(value) is not (int if fields[key]["type"] == "integer" else str):
                raise Refused
        if "directory" in args and not self.may_list(folder(args["directory"])):
            raise Refused
        if "path" in args and not self.may_read(relative(args["path"])):
            raise Refused
        if "offset" in args and not 0 <= args["offset"] <= MAX_FILE:
            raise Refused
        if "etag" in args and not (re.fullmatch(r'"[A-Za-z0-9._:-]{1,160}"', args["etag"]) and 0 < len(args["file_id"]) <= 256):
            raise Refused

    def location(self, work, path):
        drives = work / "drives.json"
        self.client.run("api", "opencloud", "GET", "/graph/v1.0/me/drives", "--output", str(drives))
        spaces = [d["id"] for d in json.loads(bounded(drives, MAX_CLI_OUTPUT))["value"] if d.get("driveType") == "personal"]
        if len(spaces) != 1 or not re.fullmatch(r"[A-Za-z0-9_!@$.:~-]{1,256}", spaces[0]) or ".." in spaces[0]:
            raise Refused
        base = f"/dav/spaces/{spaces[0]}/{self.root}"
        return base if path == "." else f"{base}/{path}"

    def listing(self, work, path):
        out = work / "listing.json"
        self.client.run("transfer", self.service, "list", "--path", self.location(work, path), "--output", str(out))
        data = json.loads(bounded(out, MAX_LISTING))
        rows = data["entries"]
        if data["depth"] != 1 or type(rows) is not list or len(rows) > 256 or data["count"] != len(rows):
            raise Refused
        for row in rows:
            if type(row) is not dict or set(row) != {"name", "type"} or row["type"] not in ("file", "folder") or "/" in relative(row["name"]):
                raise Refused
        if len({row["name"] for row in rows}) != len(rows):
            raise Refused
        return {"entries": rows}

    def snapshot(self, work, path):
        return self.snapshot_at(work, self.location(work, path))

    def snapshot_at(self, work, location):
        out = work / "snapshot"
        meta = json.loads(self.client.run("transfer", self.service, "snapshot", "--path", location, "--output", str(out)))
        data = bounded(out, MAX_FILE)
        if len(data) != meta["size"] or hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise Refused
        return {key: meta[key] for key in ("etag", "file_id", "size", "sha256")}, data


def complete(info, **fields):
    return {"resultType": "complete", "_meta": {META + "serverInfo": info}, **fields}


class Server:
    """Handles one request at a time and keeps no state between requests.

    The backend answers call(name, args). Other adapters pass their own tools."""

    def __init__(self, backend, tools=TOOLS, info=SERVER, open_world=False):
        self.backend, self.tools, self.info, self.open_world = backend, tools, info, open_world

    def handle(self, request):
        """Return a reply, or None for a notification."""
        def error(code, message, data=None):
            body = {"code": code, "message": message, **({"data": data} if data else {})}
            return {"jsonrpc": "2.0", **({"id": request["id"]} if valid_id else {}), "error": body}

        valid_id = type(request) is dict and (type(request.get("id")) is int or type(request.get("id")) is str and len(request["id"]) <= 128)
        if type(request) is not dict or request.get("jsonrpc") != "2.0" or type(request.get("method")) is not str:
            return error(-32600, "Invalid request")
        if "id" not in request:
            return None
        if not valid_id or set(request) - {"jsonrpc", "id", "method", "params"}:
            return error(-32600, "Invalid request")
        method, params = request["method"], request.get("params", {})
        if method == "initialize":
            return error(-32601, f"This server supports only stateless MCP {VERSION}.")
        meta = params.get("_meta") if type(params) is dict else None
        if type(meta) is not dict or type(meta.get(META + "protocolVersion")) is not str:
            return error(-32602, "Missing request metadata")
        if meta[META + "protocolVersion"] != VERSION:
            return error(-32022, "Unsupported protocol version",
                         {"supported": [VERSION], "requested": meta[META + "protocolVersion"][:64]})
        if type(meta.get(META + "clientCapabilities")) is not dict:
            return error(-32602, "Missing request metadata")
        rest = {k: v for k, v in params.items() if k != "_meta"}
        if method in ("server/discover", "tools/list"):
            if rest:
                return error(-32602, "Unexpected parameters")
            fields = {"tools": tool_list(self.tools, self.open_world)} if method == "tools/list" else {"supportedVersions": [VERSION], "capabilities": {"tools": {}}}
            result = complete(self.info, ttlMs=300000, cacheScope="private", **fields)
        elif method == "tools/call":
            if set(rest) - {"name", "arguments"} or type(rest.get("name")) is not str or rest["name"] not in self.tools:
                return error(-32602, "Unknown tool or unexpected parameters")
            try:
                text, failed = json.dumps(self.backend.call(rest["name"], rest.get("arguments", {})), ensure_ascii=False), False
            except Exception:  # anything else would end the worker, and every later call would wait for nothing
                text, failed = DENIED, True
            result = complete(self.info, content=[{"type": "text", "text": text}], isError=failed)
        else:
            return error(-32601, "Method not supported")
        return {"jsonrpc": "2.0", "id": request["id"], "result": result}


def parse(line):
    def unique(pairs):
        out = dict(pairs)
        if len(out) != len(pairs):
            raise ValueError
        return out

    def constant(_):
        raise ValueError
    return json.loads(line.decode("utf-8"), object_pairs_hook=unique, parse_constant=constant)


class Stdio:
    """Reads on one thread and works on another, so a request can be cancelled."""

    def __init__(self, server, client, source, sink):
        self.server, self.client, self.source, self.sink = server, client, source, sink
        self.ready = threading.Condition()
        self.waiting = collections.deque()
        self.active = None  # ID now being worked on
        self.dropped = False  # the active request was cancelled
        self.closed = False

    def write(self, reply):
        self.sink.write(json.dumps(reply, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
        self.sink.flush()

    def fail(self, code, message, request=None):
        with self.ready:
            self.write({"jsonrpc": "2.0", **({"id": request["id"]} if request else {}), "error": {"code": code, "message": message}})

    def cancel(self, request):
        params = request.get("params")
        target = params.get("requestId") if type(params) is dict else None
        if type(target) not in (int, str):
            return
        with self.ready:
            self.waiting = collections.deque(r for r in self.waiting if not self.same(r["id"], target))
            if self.active is not None and self.same(self.active, target):
                self.dropped = True
                self.client.cancel()

    @staticmethod
    def same(a, b):
        return type(a) is type(b) and a == b

    def work(self):
        while True:
            with self.ready:
                self.ready.wait_for(lambda: self.waiting or self.closed)
                if self.closed:
                    return
                request = self.waiting.popleft()
                self.active, self.dropped = request["id"], False
                self.client.begin()
            reply = self.server.handle(request)
            with self.ready:
                if not self.dropped and not self.closed:
                    self.write(reply)
                self.active = None

    def serve(self):
        worker = threading.Thread(target=self.work)
        worker.start()
        try:
            while True:
                line = self.source.readline(MAX_FRAME + 1)
                if not line:
                    break
                if not line.endswith(b"\n"):
                    self.fail(-32700, "Frame too large or incomplete")
                    break
                try:
                    request = parse(line)
                except (ValueError, RecursionError):
                    self.fail(-32700, "Invalid frame")
                    continue
                if type(request) is dict and request.get("jsonrpc") == "2.0" and "id" not in request:
                    if request.get("method") == "notifications/cancelled":
                        self.cancel(request)
                    continue
                if type(request) is not dict or type(request.get("id")) not in (int, str):
                    self.fail(-32600, "Invalid request")
                    continue
                with self.ready:
                    known = [r["id"] for r in self.waiting] + ([] if self.active is None else [self.active])
                    accept = len(self.waiting) < MAX_WAITING and not any(self.same(i, request["id"]) for i in known)
                    if accept:
                        self.waiting.append(request)
                        self.ready.notify()
                if not accept:
                    self.fail(-32600, "Too many waiting requests or a repeated ID", request)
        except BrokenPipeError:
            pass
        finally:
            with self.ready:
                self.closed = True
                self.client.cancel()
                self.ready.notify()
            worker.join()


# GoreeCloud Drive: the same reader for one whole Drive, named by its ID. The client
# signs in as a program, and checks by itself that it was let into this Drive only.
DRIVE = {"name": "goreecloud-mesh-drive", "version": "0.1.0"}
SPACE = re.compile(r"[A-Za-z0-9-]{1,64}\$[A-Za-z0-9-]{1,64}")


def named_drive(tools):
    """The same tools, called and described as Drive."""
    return json.loads(json.dumps(tools).replace("opencloud_", "drive_"))


DRIVE_TOOLS = named_drive(TOOLS)


class Drive(OpenCloud):
    service = "drive"

    def __init__(self, client, space, paths=(), directories=(), trees=()):
        super().__init__(client, "Drive", paths, directories, trees)
        if type(space) is not str or not SPACE.fullmatch(space):
            raise Refused
        self.space = space

    def location(self, work, path):
        base = f"/dav/spaces/{self.space}"
        return base if path == "." else f"{base}/{path}"

    def call(self, name, args):
        return super().call(name.replace("drive_", "opencloud_", 1), args)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--client", required=True, help="absolute path of your OpenCloud command-line client")
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument("--root", help="top folder in your personal space; nothing outside it can be reached")
    where.add_argument("--space", help="ID of one GoreeCloud Drive that its owner let your client into; the tools are then called drive_...")
    p.add_argument("--allow-path", action="append", default=[], help="exact file, relative to the root; repeatable")
    p.add_argument("--allow-directory", action="append", default=[], help="exact folder to list, or . for the root; repeatable")
    p.add_argument("--allow-tree", action="append", default=[], help="folder to list and read Markdown files from, at any depth; repeatable, never the root")
    a = p.parse_args()
    if os.getuid() == 0 or not (a.allow_path or a.allow_directory or a.allow_tree) or len(a.allow_path) > 64 or len(a.allow_directory) > 32 or len(a.allow_tree) > 8:
        p.error("run as a normal user with at least one path or folder")
    os.umask(0o077)
    try:
        client = Client(a.client)
        permitted = (a.allow_path, a.allow_directory, a.allow_tree)
        server = Server(Drive(client, a.space, *permitted), DRIVE_TOOLS, DRIVE) if a.space else Server(OpenCloud(client, a.root, *permitted))
    except Refused:
        p.error("the client, root or a permitted path is not acceptable")
    Stdio(server, client, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
