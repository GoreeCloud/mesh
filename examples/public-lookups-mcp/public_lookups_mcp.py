#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only lookups on public services over stateless MCP 2026-07-28 on stdio.

Development only. It checks for app updates, web addresses and packages. It has
no listener and no credentials.
"""
import argparse
import concurrent.futures
import datetime
import http.client
import json
import os
import pathlib
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "opencloud-mcp"), str(HERE.parent / "server-status-mcp")]  # installed copies sit side by side
from opencloud_mcp import Commands, Refused, Server, Stdio, parse  # noqa: E402
from server_status_mcp import FAILURES, plain, private_file  # noqa: E402

SERVER = {"name": "goreecloud-mesh-public-lookups", "version": "0.1.0"}
SYSTEMS = {"npm": "npm", "pypi": "PyPI", "cargo": "crates.io", "go": "Go", "maven": "Maven", "nuget": "NuGet", "rubygems": "RubyGems"}
TEXT = {"type": "string"}
TOOLS = {
    "app_updates": ("Check which of the owner's installed apps and services have a newer version or build out, and which are up to date.", {}),
    "addresses_status": ("Check whether the owner's web addresses answer, and how many days their certificates have left. Problems come first.", {}),
    "package_info": (
        "Look up a software package: newest stable version, release date, license, and known vulnerabilities of one version with the version that fixes each. "
        "The name goes to public services, so never look up a private one.",
        {"system": {"type": "string", "enum": sorted(SYSTEMS)}, "name": {**TEXT, "description": "Maven: group:artifact"}, "version": {**TEXT, "description": "One version, or latest"}}),
}
HOSTS = {"api.deps.dev", "api.osv.dev", "github.com", "auth.docker.io", "registry-1.docker.io"}
MAX_REPLY = 16 * 1024 * 1024
ROWS = 10
RANK = "MALICIOUS", "CRITICAL", "HIGH", "MODERATE", "LOW", "unknown"
EARLY = re.compile(r"alpha|beta|rc|cr\d|dev|pre|snapshot|canary|nightly|next|eap|-m\d|(?<=\d)[abc]\d", re.I)
INDEX = "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json"


class Raw(urllib.request.HTTPErrorProcessor):
    """Hands back every reply as it is, so a redirect is never followed."""

    def http_response(self, request, response):
        return response

    https_response = http_response


def fetch(url, data=None, method=None, **headers):
    """Returns the status, headers and body of one request to a listed service."""
    if urllib.parse.urlsplit(url).hostname not in HOSTS:
        raise Refused
    headers = {"User-Agent": "goreecloud-mesh-lookups (+https://github.com/GoreeCloud/mesh)", **headers}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Raw(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(urllib.request.Request(url, data, headers, method=method), timeout=10) as r:
        body = r.read(MAX_REPLY + 1)
        if len(body) > MAX_REPLY:
            raise Refused
        return r.status, r.headers, body


def probe(host):
    """Returns the HTTP status of a site's first page and the days its certificate has left."""
    c = http.client.HTTPSConnection(host, timeout=8, context=ssl.create_default_context())
    try:
        c.request("GET", "/", headers={"User-Agent": "goreecloud-mesh-lookups"})
        ends = ssl.cert_time_to_seconds(c.sock.getpeercert()["notAfter"])
        return c.getresponse().status, int((ends - time.time()) // 86400)
    except http.client.HTTPException:
        raise Refused from None
    finally:
        c.close()


def number(text):
    """The first dotted number in a version or tag, such as 2026.8.7 in version/2026.8.7."""
    found = re.search(r"\d+(?:\.\d+)+", text)
    if not found:
        raise Refused
    return found.group()


def order(version):
    parts = [int(n) for n in re.findall(r"\d+", re.split(r"[-+]", version)[0])]
    while parts and parts[-1] == 0:
        parts.pop()
    return parts


def place(version):
    """Sorts a test version, such as 2.0.0-rc.1, before the stable version of the same number."""
    early = EARLY.search(version)
    if not early:
        return order(version), True, "", []
    kind, rest = re.sub("[^a-z]", "", early.group().lower()), version[early.start():]
    return order(version[:early.start()]), False, kind, [int(n) for n in re.findall(r"\d+", rest)]


class Config:
    """Which apps and addresses to check, chosen by the operator."""

    def __init__(self, path):
        d = parse(private_file(path))
        if type(d) is not dict or not d or set(d) - {"apps", "addresses", "certificate_days", "packages"}:
            raise Refused
        self.apps, self.addresses, self.days = d.get("apps", []), d.get("addresses", {}), d.get("certificate_days", 14)
        self.packages = d.get("packages", False)
        if type(self.apps) is not list or len(self.apps) > 64 or type(self.addresses) is not dict or len(self.addresses) > 64:
            raise Refused
        if type(self.packages) is not bool or type(self.days) is not int or not 0 < self.days <= 365:
            raise Refused
        for a in self.apps:
            if type(a) is not dict or not {"name"} < set(a) <= {"name", "container", "version_from", "releases", "image"} or ("releases" in a) == ("image" in a):
                raise Refused
            if not 0 < len(a["name"]) <= 60 or not a["name"].isprintable():
                raise Refused
            # Without a container, the entry is Docker itself.
            if "container" in a and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", a["container"]) or "container" not in a and set(a) != {"name", "releases"}:
                raise Refused
            if not re.fullmatch(r"label|tag|env:[A-Z_]{1,40}", a.get("version_from", "label")):
                raise Refused
            if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}" + (":[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}" if "image" in a else ""), a.get("releases") or a["image"]):
                raise Refused
        if len({a["name"] for a in self.apps}) != len(self.apps):
            raise Refused
        for host, codes in self.addresses.items():
            if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", host):
                raise Refused
            if type(codes) is not list or not codes or not all(type(c) is int and 100 <= c <= 599 for c in codes):
                raise Refused

    def tools(self):
        on = {"app_updates": self.apps, "addresses_status": self.addresses, "package_info": self.packages}
        return {name: tool for name, tool in TOOLS.items() if on[name]}


class Lookups:
    def __init__(self, config, commands, fetch=fetch, probe=probe, docker="/usr/bin/docker"):
        self.config, self.commands, self.fetch, self.probe, self.docker = config, commands, fetch, probe, docker

    def call(self, name, args):
        if name not in self.config.tools() or type(args) is not dict:
            raise Refused
        if name == "package_info":
            return self.package(**args)
        if args:
            raise Refused
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        return {"checked": now, **(self.updates() if name == "app_updates" else self.sites())}

    @staticmethod
    def together(work, items):
        """Does the network part of several checks at once. A failed one is None."""
        def one(item):
            try:
                return work(item)
            except FAILURES + (http.client.HTTPException,):
                return None
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            return list(pool.map(one, items))

    def json(self, url, data=None):
        status, _, body = self.fetch(url, data, **({"Content-Type": "application/json"} if data else {}))
        if status == 404:
            return None
        if status != 200:
            raise Refused
        d = parse(body)
        if type(d) is not dict:
            raise Refused
        return d

    # Updates

    def updates(self):
        apps = self.config.apps
        running = []
        for a in apps:  # one at a time, because a cancel stops one command
            try:
                running.append(self.running(a))
            except FAILURES:
                running.append(None)
        newest = self.together(self.newest, apps)
        updates, builds, current, unknown = [], [], [], []
        for a, have, new in zip(apps, running, newest, strict=True):
            if have is None or new is None or "releases" in a and have[0] is None:
                unknown.append(a["name"])
            elif "image" in a and new not in have[1]:
                builds.append({"name": a["name"], "running": have[0], "built": have[2], "image": a["image"]})
            elif "releases" in a and order(new) > order(have[0]):
                updates.append({"name": a["name"], "running": have[0], "newest": new, "releases": a["releases"]})
            else:
                current.append(a["name"])
        return {"updates": updates, "newer_builds": builds, "up_to_date": current, "could_not_check": unknown}

    def running(self, app):
        """The version, image digests and build date of a container. Its own settings can hold secrets and are never read."""
        if "container" not in app:
            return number(self.commands.execute([self.docker, "version", "--format", "{{.Server.Version}}"]).decode()), [], None
        image = self.commands.execute([self.docker, "container", "inspect", "--format", "{{.Image}}", app["container"]]).decode().strip()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
            raise Refused
        d = parse(self.commands.execute([self.docker, "image", "inspect", "--format", "{{json .}}", image]))
        source = app.get("version_from", "label")
        settings = d["Config"]
        if source == "label":
            text = (settings.get("Labels") or {}).get("org.opencontainers.image.version", "")
        elif source == "tag":
            text = " ".join(t.rsplit(":", 1)[1] for t in d.get("RepoTags") or [])
        else:
            text = " ".join(e.split("=", 1)[1] for e in settings.get("Env") or [] if e.startswith(source[4:] + "="))
        try:
            version = number(text)
        except Refused:
            version = None
        return version, [x.rsplit("@", 1)[1] for x in d.get("RepoDigests") or []], plain(d["Created"])[:10]

    def newest(self, app):
        if "releases" in app:
            status, headers, _ = self.fetch(f"https://github.com/{app['releases']}/releases/latest", method="HEAD")
            tag = (headers.get("Location") or "").partition("/releases/tag/")[2]
            if status != 302:
                raise Refused
            return number(urllib.parse.unquote(tag))
        name, tag = app["image"].split(":")
        token = self.json(f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{name}:pull")["token"]
        status, headers, _ = self.fetch(f"https://registry-1.docker.io/v2/{name}/manifests/{tag}", method="HEAD", Authorization=f"Bearer {token}", Accept=INDEX)
        digest = headers.get("Docker-Content-Digest") or ""
        if status != 200 or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise Refused
        return digest

    # Web addresses

    def sites(self):
        problems, rows = [], {}

        def visit(host):
            try:
                return self.probe(host)
            except ssl.SSLCertVerificationError:
                return None, None
        for host, found in zip(self.config.addresses, self.together(visit, self.config.addresses), strict=True):
            if found is None:
                problems.append(f"{host} does not answer")
            elif found[0] is None:
                problems.append(f"{host} has a certificate that is not valid")
            else:
                status, days = found
                rows[host] = {"status": status, "certificate_days": days}
                if status not in self.config.addresses[host]:
                    problems.append(f"{host} answers with status {status}")
                if days < self.config.days:
                    problems.append(f"the certificate of {host} ends in {days} days")
        return {"problems": problems, "addresses": rows}

    # Packages

    def package(self, system, name, version):
        if system not in SYSTEMS or not all(type(x) is str and ".." not in x for x in (name, version)):
            raise Refused
        if not re.fullmatch(r"[A-Za-z0-9@][A-Za-z0-9._/:@+~-]{0,199}", name) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+~!-]{0,99}", version):
            raise Refused
        if system == "pypi":
            name = re.sub(r"[-_.]+", "-", name).lower()
        if system == "go" and version[0].isdigit():
            version = "v" + version
        base = f"https://api.deps.dev/v3/systems/{system}/packages/{urllib.parse.quote(name, safe='')}"
        found = self.json(base)
        if found is None:
            return {"found": False}
        latest, early = self.latest(found["versions"])
        asked = latest if version == "latest" else version
        about = lambda v: self.json(f"{base}/versions/{urllib.parse.quote(v, safe='')}")
        query = json.dumps({"version": asked, "package": {"name": name, "ecosystem": SYSTEMS[system]}}).encode()
        info, mine, flaws = self.together(lambda work: work() or {}, [lambda: about(latest), lambda: about(asked), lambda: self.json("https://api.osv.dev/v1/query", query)])
        if None in (info, mine, flaws):
            raise Refused
        result = {"found": True, "latest": latest, "released": plain(info["publishedAt"])[:10], "license": plain(" and ".join(info["licenses"])) or None}
        if early:
            result["test_version"] = early
        result["checked_version"] = asked
        if not mine:
            return {**result, "note": "this version does not exist, so nothing is known about it"}
        if mine.get("isDeprecated"):
            result["deprecated"] = plain(mine.get("deprecatedReason") or "yes")
        rows = self.flaws(flaws.get("vulns") or [], name, asked)
        result["vulnerabilities"] = rows[:ROWS]
        if len(rows) > ROWS:
            result["more_vulnerabilities"] = len(rows) - ROWS
        if flaws.get("next_page_token"):
            result["note"] = "the list of vulnerabilities is not complete"
        return result

    @staticmethod
    def latest(versions):
        """The newest stable version. The source sometimes names a test version as the default."""
        names = [plain(v["versionKey"]["version"]) for v in versions]
        default = next((n for n, v in zip(names, versions, strict=True) if v.get("isDefault")), None)
        if default and not EARLY.search(default):
            return default, None
        stable = [n for n, v in zip(names, versions, strict=True) if not EARLY.search(n) and not v.get("isDeprecated")]
        if stable:
            return max(stable, key=order), default
        if not names:
            raise Refused
        return default or max(names, key=order), None

    @staticmethod
    def flaws(found, name, version):
        rows, seen = [], set()
        for v in sorted(found, key=lambda v: not v["id"].startswith("GHSA-")):  # the same flaw can have several entries
            names = {v["id"], *(v.get("aliases") or [])}
            if v["id"] in seen or names & seen:
                continue
            seen |= names
            fixes = [e["fixed"] for a in v.get("affected") or [] if (a.get("package") or {}).get("name", "").lower() == name.lower()
                     for r in a.get("ranges") or [] if r.get("type") != "GIT" for e in r.get("events") or [] if "fixed" in e]
            later = sorted((f for f in fixes if place(f) > place(version)), key=place)
            level = "MALICIOUS" if v["id"].startswith("MAL-") else (v.get("database_specific") or {}).get("severity")
            rows.append({"id": plain(v["id"]), "severity": level if level in RANK else "unknown", "summary": plain(v.get("summary") or ""), "fixed_in": plain(later[0]) if later else None})
        return sorted(rows, key=lambda r: RANK.index(r["severity"]))


class Child:
    """Works in a separate process, so that a cancelled or slow call can be stopped."""

    def __init__(self, commands, config):
        self.commands, self.config = commands, config

    def call(self, name, args):
        return parse(self.commands.execute([sys.executable, "-B", str(pathlib.Path(__file__).resolve()), "--config", self.config, "--once", json.dumps([name, args])]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", required=True, help="absolute path of a settings file that only you can change")
    p.add_argument("--once", help=argparse.SUPPRESS)  # used by Child
    a = p.parse_args()
    if os.getuid() == 0:
        p.error("run as a normal user")
    os.umask(0o077)
    try:
        config = Config(a.config)
    except FAILURES:
        p.error("the settings file is not acceptable")
    commands = Commands()
    if a.once:
        commands.seconds = 10
        try:
            print(json.dumps(Lookups(config, commands).call(*json.loads(a.once)), ensure_ascii=False))
        except FAILURES + (http.client.HTTPException,):
            sys.exit(1)
        return
    commands.seconds = 60
    Stdio(Server(Child(commands, a.config), config.tools(), SERVER, open_world=True), commands, sys.stdin.buffer, sys.stdout.buffer).serve()


if __name__ == "__main__":
    main()
