#!/usr/bin/env python3
"""Owner-local SearXNG CLI for the existing authorized NetBird route."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

HOST = "searxng.goreecloud.com"
MESH = ipaddress.ip_network("100.73.0.0/16")
MAX_QUERY = 2048
MAX_RESULT = 2 * 1024 * 1024

def fail(message):
    raise SystemExit("Error: " + message)

def query_bytes(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            s = os.fstat(stream.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) != 0o600 or s.st_size > MAX_QUERY:
                fail("Query file must be owner-only 0600, regular, and at most 2048 bytes.")
            raw = stream.read(MAX_QUERY + 1)
        q = raw.decode("utf-8").strip()
    except (OSError, UnicodeError):
        fail("Query file is not a readable private UTF-8 file.")
    if len(raw) > MAX_QUERY or not q or any(ord(c) < 32 or ord(c) == 127 for c in q):
        fail("Invalid query.")
    return q.encode("utf-8")

def verify_route(value):
    try:
        ip = ipaddress.IPv4Address(value)
        if ip not in MESH:
            fail("Only the verified GoreeCloud Mesh address range is permitted.")
        result = subprocess.run(["/usr/sbin/ip", "-j", "route", "get", str(ip)],
                                capture_output=True, timeout=5, check=True)
        rows = json.loads(result.stdout)
        if len(rows) != 1 or rows[0].get("dev") != "wt0":
            fail("Destination is not routed over the authorized NetBird interface.")
        return str(ip)
    except (ValueError, OSError, subprocess.SubprocessError, TypeError, KeyError, AttributeError):
        fail("Unable to verify private Mesh route.")

def private_parent(path):
    try:
        info = path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            fail("Output parent must be an existing owner-only 0700 directory.")
        if path.exists() or path.is_symlink():
            fail("Refusing to overwrite output.")
    except OSError:
        fail("Invalid output directory.")

def request_search(ip, query, directory):
    # Explicit TLS hostname, fixed destination, no inherited curl config, no proxy,
    # no redirects, and query passed via stdin rather than URL or process arguments.
    with tempfile.TemporaryDirectory(prefix=".gc-search-", dir=directory) as temp:
        raw = Path(temp) / "response"
        cmd = ["/usr/bin/curl", "--disable", "--silent", "--show-error",
               "--noproxy", "*", "--proto", "=https", "--connect-timeout", "5",
               "--max-time", "25", "--max-filesize", str(MAX_RESULT),
               "--resolve", HOST + ":443:" + ip,
               "--header", "Accept: application/json",
               "--data-urlencode", "q@-", "--data-urlencode", "format=json",
               "--output", str(raw), "--write-out", "%{http_code} %{ssl_verify_result}",
               "https://" + HOST + "/search"]
        try:
            p = subprocess.run(cmd, input=query, capture_output=True, timeout=30)
            if p.returncode or p.stdout != b"200 0":
                status = p.stdout.split()
                code = status[0].decode("ascii") if len(status) == 2 and len(status[0]) == 3 and status[0].isdigit() else "unknown"
                fail("Search failed (HTTP " + code + "); no retry or access-control bypass.")
            if raw.stat().st_size > MAX_RESULT:
                fail("Search response exceeds 2 MiB.")
            body = raw.read_bytes()
            result = json.loads(body)
            if not isinstance(result, dict) or not isinstance(result.get("results"), list):
                fail("Unexpected search response.")
            return body, len(result["results"])
        except (OSError, ValueError, subprocess.SubprocessError):
            fail("Search transport or response failed; contents suppressed.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="gc-searxng 0.1.0")
    parser.add_argument("--mesh-address", required=True, help="Independently verified VPS Mesh peer IPv4")
    parser.add_argument("--query-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confirm-upstream", action="store_true")
    args = parser.parse_args()
    if not args.confirm_upstream:
        fail("Search may send your query upstream; require --confirm-upstream.")
    private_parent(args.output)
    q = query_bytes(args.query_file)
    ip = verify_route(args.mesh_address)
    body, count = request_search(ip, q, args.output.parent)
    try:
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(body)
            out.flush()
            os.fsync(out.fileno())
    except OSError:
        fail("Private result could not be saved; no overwrite.")
    print(f"Search succeeded; {count} results saved privately; contents suppressed.")

if __name__ == "__main__":
    main()
