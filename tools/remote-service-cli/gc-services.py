#!/usr/bin/env python3
"""Operator-only, fixed-origin CLI for GoreeCloud's temporary self-hosted services.

Python standard library only. API credentials are never accepted on argv.
This is not a deployed GoreeCloud Mesh controller or a backup system.
"""
import argparse
import base64
import getpass
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

SERVICES = {
    "authentik": ("https://authentik.goreecloud.com", "/api/v3/", "bearer", "/api/v3/core/users/me/"),
    "radicale": ("https://radicale.goreecloud.com", "/", "basic", "/"),
    "ntfy": ("https://ntfy.goreecloud.com", "/", "bearer", "/"),
    "drive": ("https://drive.goreecloud.com", "/graph/v1.0/", "identity", "/graph/v1.0/me"),
    "adguard": ("http://127.0.0.1:3000", "/control/", "basic",
                 "/control/status"),
}
SCOPED_READS = frozenset(("authentik","radicale","ntfy"))
STATUS = {
    "stirling": "https://stirling-pdf.goreecloud.com/api/v1/info/status",
}
CADDYFILE = Path("/opt/goreecloud-temp/Caddyfile")
CONF = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "goreecloud" / "service-cli"
# Where an account for programs signs in. Drive accepts nothing else.
IDENTITY = "https://identity.goreecloud.com/realms/personal"
IDENTITY_TOKEN = IDENTITY + "/protocol/openid-connect/token"
OPENSSL = "/usr/bin/openssl"
P256 = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d03010703420004")
STORES = {"drive": "Drive"}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
METHODS = WRITE_METHODS | {"GET", "HEAD"}

def fail(message):
    raise SystemExit("Error: " + message)

def run(args):
    try:
        p = subprocess.run(args, check=False, capture_output=True, text=True, timeout=25)
    except (OSError, subprocess.TimeoutExpired):
        fail("Required local executable is missing or timed out.")
    if p.returncode:
        fail("Local command failed (no credential or config contents shown).")
    return p.stdout.strip()

def private_dir():
    if CONF.is_symlink():
        fail("Credential directory is a symlink.")
    CONF.mkdir(parents=True, exist_ok=True, mode=0o700)
    st = CONF.stat()
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        fail("Credential directory must be owned by you and mode 0700.")

def private_file(service):
    if service not in SERVICES:
        fail("Credential service is not supported.")
    return CONF / (service + ".json")

def credential(service):
    path = private_file(service)
    try:
        st_dir = CONF.lstat()
        if not stat.S_ISDIR(st_dir.st_mode) or st_dir.st_uid != os.getuid() or stat.S_IMODE(st_dir.st_mode) != 0o700:
            fail("Credential directory must be a regular owner-only 0700 directory.")
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600:
            fail("Credential file must be a regular, owner-only 0600 file.")
        with path.open(encoding="utf-8") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict) or not isinstance(cfg.get("secret"), str):
            fail("Credential format is invalid.")
        return cfg
    except FileNotFoundError:
        fail("No private credential for " + service + ". Run: gc-services login " + service)
    except (OSError, ValueError):
        fail("Credential cannot be read.")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(request.full_url, code, "Redirect refused", headers, fp)

def opener():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        NoRedirect(),
    )

def signed(key, data):
    # The key goes to OpenSSL through a pipe of its own: not a file, not an argument.
    r, w = os.pipe()
    try:
        os.write(w, key.encode()); os.close(w); w = None
        done = subprocess.run([OPENSSL, *data[0], f"/dev/fd/{r}"], input=data[1], pass_fds=(r,), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"}, timeout=15)
    except (OSError, subprocess.SubprocessError): fail("The key of the program could not be used.")
    finally:
        os.close(r)
        if w is not None: os.close(w)
    if done.returncode: fail("The key of the program could not be used.")
    return done.stdout

def proof(client, key):
    # RFC 7523 with ES256: says who asks, to whom, once, and for one minute.
    b64 = lambda raw: base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    public = signed(key, (("pkey", "-pubout", "-outform", "DER", "-in"), b""))
    if len(public) != 91 or not public.startswith(P256): fail("The key of the program must be a P-256 key.")
    name = json.dumps({"crv": "P-256", "kty": "EC", "x": b64(public[27:59]), "y": b64(public[59:])}, separators=(",", ":"), sort_keys=True)
    now = int(time.time())
    head = {"alg": "ES256", "typ": "JWT", "kid": b64(hashlib.sha256(name.encode()).digest())}
    says = {"iss": client, "sub": client, "aud": IDENTITY, "iat": now, "nbf": now, "exp": now + 55, "jti": b64(secrets.token_bytes(24))}
    text = ".".join(b64(json.dumps(part, separators=(",", ":")).encode()) for part in (head, says))
    der = signed(key, (("dgst", "-sha256", "-sign"), text.encode()))
    # Two numbers in ASN.1 become 64 bytes, as JWS wants them.
    try:
        n = der[3]; m = der[5 + n]; a, b = der[4:4 + n], der[6 + n:6 + n + m]
        if der[0] != 48 or der[1] != len(der) - 2 or der[2] != 2 or der[4 + n] != 2 or 6 + n + m != len(der): raise ValueError()
        raw = b"".join(int.from_bytes(v, "big").to_bytes(32, "big") for v in (a, b))
    except (IndexError, ValueError, OverflowError): fail("The key of the program gave no usable signature.")
    return text + "." + b64(raw)

def identity_token(cfg):
    # The program shows that it holds its key and gets a token that lasts minutes. The
    # token is kept for this process only and never written down. "openid" lets Identity
    # tell Drive whose token it is.
    client, secret = cfg.get("client_id"), cfg.get("secret")
    if not isinstance(client, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", client) or not isinstance(secret, str) or not re.fullmatch(r"-----BEGIN PRIVATE KEY-----\n[A-Za-z0-9+/=\n]{40,400}\n-----END PRIVATE KEY-----\n?", secret):
        fail("Invalid program credential.")
    if cfg.get("_token"): return cfg["_token"]
    form = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "openid", "client_id": client,
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer", "client_assertion": proof(client, secret)})
    req = urllib.request.Request(IDENTITY_TOKEN, method="POST", data=form.encode("ascii"), headers={"Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "GoreeCloud-service-cli/0.1"})
    try:
        with opener().open(req, timeout=15) as resp:
            raw = resp.read(65537)
            if resp.status != 200 or len(raw) > 65536: raise ValueError()
        answer = json.loads(raw)
        token = answer["access_token"]
        if str(answer.get("token_type", "")).lower() != "bearer" or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{16,16384}", token) or "refresh_token" in answer:
            raise ValueError()
    except urllib.error.HTTPError as e:
        fail(f"Identity refused the program account (HTTP {e.code}); response suppressed.")
    except (OSError, ValueError, KeyError, TypeError, TimeoutError):
        fail("Identity could not be reached or gave no usable answer; response suppressed.")
    cfg["_token"] = token
    return token

def authorization(service, cfg):
    kind = SERVICES[service][2]
    if kind == "identity": return "Bearer " + identity_token(cfg)
    if kind == "bearer": return "Bearer " + cfg["secret"]
    return "Basic " + base64.b64encode((cfg["username"] + ":" + cfg["secret"]).encode("utf-8")).decode("ascii")

def store_credential(service):
    cfg = credential(service)
    cfg["_store"] = service
    return cfg

def checked_path(service, path):
    if service in SCOPED_READS: fail("Use the dedicated scoped read command, not arbitrary API paths.")
    prefixes = (SERVICES[service][1],)
    if not path.startswith(prefixes):
        fail("API path is outside the service's permitted prefix.")
    parts = urllib.parse.urlsplit(path)
    decoded = parts.path
    # Upstream routers may decode multiple times; reject ambiguous traversal.
    for _ in range(3):
        next_value = urllib.parse.unquote(decoded)
        if next_value == decoded:
            break
        decoded = next_value
    if "%" in decoded or any(ord(ch)==127 for ch in decoded):
        fail("Unsafe encoded API path.")
    if (parts.scheme or parts.netloc or parts.fragment or
        "\\" in decoded or "//" in decoded or ".." in decoded or
        any(ord(ch) < 32 for ch in decoded) or
        not decoded.startswith(prefixes) or
        any(ord(ch) < 32 for ch in path)):
        fail("Unsafe API path.")
    return path

def request(service, method, path, data=None, cfg=None, output=None, quiet=False, content_type="application/json", extra_headers=None, transfer_mode=False):
    base, _, auth, _ = SERVICES[service]
    if not (transfer_mode and service in STORES and path.startswith("/dav/spaces/")):
        checked_path(service, path)
    headers = {"Accept": "application/json", "User-Agent": "GoreeCloud-service-cli/0.1"}
    if service in STORES:
        headers["Host"] = service+".goreecloud.com"
    if cfg is not None:
        headers["Authorization"] = authorization(service, cfg)
    if data is not None:
        headers["Content-Type"] = content_type
    if extra_headers:headers.update(extra_headers)
    req = urllib.request.Request(base + path, headers=headers, data=data, method=method)
    try:
        with opener().open(req, timeout=20) as resp:
            limit=(32 if transfer_mode else 8)*1024*1024
            body = resp.read(limit+1)
            if len(body) > limit:
                fail("Response exceeds operation size limit; use a specialized client.")
            if output is not None:
                fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(body)
                print(f"HTTP {resp.status}; saved private output to {output}")
            else:
                if not quiet:
                    print(body.decode("utf-8", errors="replace") if body else f"HTTP {resp.status}")
            return resp.status
    except urllib.error.HTTPError as e:
        fail(f"Service returned HTTP {e.code} (response body suppressed).")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        fail("Network or filesystem error; credentials were not printed.")

def scoped_exchange(service, method, path, headers=None, data=None, anonymous_denial=False):
    if service not in SCOPED_READS:
        fail("Unsupported scoped service.")
    req=urllib.request.Request(SERVICES[service][0]+path,headers=headers or {},data=data,method=method)
    try:
        with opener().open(req,timeout=15) as response:
            if anonymous_denial:
                fail("Anonymous access was not denied; scoped credential validation refused.")
            b=response.read(262145)
            if len(b)>262144: fail("Scoped response exceeds 256 KiB.")
            return response.status,response.headers.get_content_type(),b
    except urllib.error.HTTPError as e:
        if anonymous_denial and e.code in (401,403): return e.code,"",b""
        fail(f"Scoped service returned HTTP {e.code}; response suppressed.")
    except (OSError,ValueError,TimeoutError):
        fail("Scoped service transport failed; response suppressed.")

def scoped_read(service,cfg,operation="auth-check"):
    if service not in SCOPED_READS or not isinstance(cfg,dict):
        fail("Unsupported scoped service or credential.")
    secret=cfg.get("secret")
    if not isinstance(secret,str) or not secret or len(secret)>4096 or any(ord(c)<32 or ord(c)==127 for c in secret):
        fail("Invalid scoped credential.")
    if service=="authentik":
        if operation!="auth-check": fail("Authentik operation not permitted.")
        if not re.fullmatch(r"[!-~]{1,4096}",secret): fail("Invalid bearer token.")
        path="/api/v3/core/users/me/"
        scoped_exchange(service,"GET",path,anonymous_denial=True)
        code,typ,body=scoped_exchange(service,"GET",path,{"Authorization":"Bearer "+secret,"Accept":"application/json"})
        try:
            obj=json.loads(body); user=obj.get("user")
            if code!=200 or typ!="application/json" or not isinstance(user,dict) or user.get("is_active") is not True or user.get("is_superuser") is not False or user.get("type") not in ("service_account","internal_service_account") or not isinstance(user.get("username"),str) or not user["username"]:
                raise ValueError()
        except (ValueError,TypeError,AttributeError):
            fail("Expected active non-superuser service account; identity details suppressed.")
        return {"check":"authenticated-service-account","state":"passed"}
    if service=="ntfy":
        if operation not in ("auth-check","latest-summary"): fail("ntfy operation not permitted.")
        topic=cfg.get("topic")
        if not isinstance(topic,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",topic) or topic.lower() in ("v1","docs","static","file","settings","app","login","signup","account") or not re.fullmatch(r"[!-~]{1,4096}",secret):
            fail("Invalid single-topic credential scope.")
        path="/"+topic+"/json?poll=1&since=latest"
        scoped_exchange(service,"GET",path,anonymous_denial=True)
        code,typ,body=scoped_exchange(service,"GET",path,{"Authorization":"Bearer "+secret,"Accept":"application/x-ndjson"})
        try:
            if code!=200 or typ!="application/x-ndjson": raise ValueError()
            rows=[json.loads(l) for l in body.splitlines() if l.strip()]
            if len(rows)>16 or any(not isinstance(x,dict) or x.get("topic")!=topic or x.get("event") not in ("message","open","keepalive","poll_request") for x in rows): raise ValueError()
            count=sum(x["event"]=="message" for x in rows)
            if count>1: raise ValueError()
        except (ValueError,TypeError,KeyError):
            fail("Invalid scoped ntfy poll response; message content suppressed.")
        return {"check":"protected-topic-read","state":"passed",**({"latest_message_available":bool(count)} if operation=="latest-summary" else {})}
    if service!="radicale" or operation not in ("auth-check","collections"):
        fail("Radicale operation not permitted.")
    user=cfg.get("username")
    if not isinstance(user,str) or not re.fullmatch(r"[A-Za-z0-9._@+-]{1,128}",user) or user in (".",".."):
        fail("Invalid Radicale principal.")
    principal="/"+urllib.parse.quote(user,safe="")+"/"
    auth="Basic "+base64.b64encode((user+":"+secret).encode("utf-8")).decode("ascii")
    body=b'<D:propfind xmlns:D="DAV:"><D:prop><D:current-user-principal/></D:prop></D:propfind>'
    hdr={"Depth":"0","Content-Type":"application/xml","Accept":"application/xml"}
    scoped_exchange(service,"PROPFIND","/",hdr,body,anonymous_denial=True)
    code,typ,raw=scoped_exchange(service,"PROPFIND","/",{**hdr,"Authorization":auth},body)
    from xml.etree import ElementTree as ET
    def parse(code,typ,raw):
        if code!=207 or typ not in ("application/xml","text/xml"): fail("Invalid DAV multistatus; content suppressed.")
        try:
            text=raw.decode("utf-8-sig")
            if "\x00" in text or "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper(): fail("Unsafe DAV XML.")
            root=ET.fromstring(text)
        except (UnicodeError,ET.ParseError): fail("Malformed DAV multistatus; content suppressed.")
        if root.tag!="{DAV:}multistatus":fail("Unexpected DAV root.")
        return root
    def ok_props(root):
        for resp in root.findall("{DAV:}response"):
            for propstat in resp.findall("{DAV:}propstat"):
                status=propstat.findtext("{DAV:}status","")
                prop=propstat.find("{DAV:}prop")
                if re.fullmatch(r"HTTP/[0-9.]+ 200(?: .*)?",status) and prop is not None: yield resp,prop
    root=parse(code,typ,raw)
    hrefs=[p.findtext("{DAV:}current-user-principal/{DAV:}href","") for _,p in ok_props(root) if p.find("{DAV:}current-user-principal") is not None]
    if len(hrefs)!=1 or urllib.parse.unquote(hrefs[0])!="/"+user+"/" or not hrefs[0].startswith("/") or hrefs[0].startswith("//"):
        fail("Authenticated principal did not match enrolled identity.")
    if operation=="auth-check":return {"check":"authenticated-dav-principal","state":"passed"}
    body=b'<D:propfind xmlns:D="DAV:"><D:prop><D:resourcetype/></D:prop></D:propfind>'
    code,typ,raw=scoped_exchange(service,"PROPFIND",principal,{"Depth":"1","Content-Type":"application/xml","Accept":"application/xml","Authorization":auth},body)
    root=parse(code,typ,raw); seen=set(); calendars=0; addressbooks=0; self_seen=False
    for resp,prop in ok_props(root):
        href=resp.findtext("{DAV:}href",""); decoded=urllib.parse.unquote(href)
        if decoded=="/"+user+"/":
            if self_seen: fail("Duplicate DAV principal response.")
            self_seen=True
            continue
        prefix="/"+user+"/"
        if not decoded.startswith(prefix) or chr(92) in decoded or not re.fullmatch(r"[^/?#%]+/",decoded[len(prefix):]) or decoded[len(prefix):] in ("./","../") or any(ord(c)<32 or ord(c)==127 for c in decoded):
            fail("DAV collection escaped enrolled principal.")
        if decoded in seen: fail("Duplicate DAV collection.")
        seen.add(decoded); rt=prop.find("{DAV:}resourcetype")
        if rt is not None and rt.find("{DAV:}collection") is not None:
            calendars+=rt.find("{urn:ietf:params:xml:ns:caldav}calendar") is not None
            addressbooks+=rt.find("{urn:ietf:params:xml:ns:carddav}addressbook") is not None
    if not self_seen: fail("DAV principal collection was not returned.")
    return {"check":"scoped-dav-collections","state":"passed","calendars":calendars,"addressbooks":addressbooks}

def login(args):
    if not sys.stdin.isatty():
        fail("Enter credentials from a private interactive VPS terminal, not chat or CLI arguments.")
    service = args.service
    cfg = {}
    if SERVICES[service][2] == "basic":
        cfg["username"] = input("Radicale username: " if service=="radicale" else "AdGuard username: ").strip()
        if not cfg["username"] or any(c in cfg["username"] for c in "\r\n:"):
            fail("Invalid username.")
    if service=="ntfy": cfg["topic"]=input("Authorized private ntfy topic: ").strip()
    if service=="drive":
        cfg["client_id"]=input("Client ID of the program account: ").strip()
    secret = getpass.getpass("API token/password (hidden): ")
    if not secret or "\r" in secret or "\n" in secret:
        fail("Invalid credential.")
    cfg["secret"] = secret
    try:
        # No credentials stored until the authenticated read succeeds.
        if service in SCOPED_READS: scoped_read(service,cfg)
        else: request(service, "GET", SERVICES[service][3], cfg=cfg, output=None, quiet=True)
    except SystemExit:
        fail("Credential not stored: authentication or API compatibility failed.")
    private_dir()
    dest = private_file(service)
    if dest.is_symlink():
        fail("Credential destination is a symlink.")
    fd, name = tempfile.mkstemp(prefix=".credential-", dir=CONF)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({k: v for k, v in cfg.items() if not k.startswith("_")}, out)
            out.write("\n")
        os.chmod(name, 0o600)
        os.replace(name, dest)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    print("Validated and saved private credential (0600).")

def http_status(name, url):
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "GoreeCloud-service-cli/0.1"})
    try:
        with opener().open(req, timeout=8) as resp:
            resp.read(64)
            print(f"{name}: HTTP {resp.status}")
    except urllib.error.HTTPError as e:
        print(f"{name}: HTTP {e.code}")
    except (urllib.error.URLError, OSError, TimeoutError):
        print(f"{name}: unavailable")

def caddy(args):
    prefix = ["docker", "exec", "goreecloud-temp-caddy", "caddy"]
    if args.action == "routes":
        # Only site names; never echo complete Caddyfile, hashes, or private config.
        lines = CADDYFILE.read_text(encoding="utf-8").splitlines()
        hosts = [line.strip().split("{")[0].strip() for line in lines
                 if line.strip().endswith("{") and not line.startswith((" ", "\t"))]
        print("\n".join(hosts) or "No site blocks detected.")
    elif args.action == "validate":
        run(prefix + ["validate", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"])
        print("Caddyfile validation passed; no reload performed.")
    elif args.action == "reload":
        if not args.confirm_write:
            fail("Live reload requires --confirm-write.")
        run(prefix + ["validate", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"])
        # Preserve currently mounted candidate before changing live runtime.
        backup_dir = CADDYFILE.parent / "backups" / "cli-caddy"
        backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        backup = backup_dir / ("Caddyfile." + str(os.getpid()) + ".pre-reload")
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out, CADDYFILE.open("rb") as src:
            shutil.copyfileobj(src, out)
        run(prefix + ["reload", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"])
        print("Caddy reload command succeeded; independently verify routes and TLS. Candidate snapshot:", backup)

def container(args):
    """Bounded diagnostics without Docker environment, mounts or secrets."""
    if args.action == "list":
        print(run(["docker", "ps", "-a", "--format", "{{.Names}} | {{.Status}}"]))
        return
    if not args.name or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", args.name):
        fail("A valid container name is required.")
    names = run(["docker", "ps", "-a", "--format", "{{.Names}}"]).splitlines()
    if args.name not in names:
        fail("Container not found in local Docker inventory.")
    if args.action == "status":
        # Never print docker inspect whole objects: they can contain credentials.
        print(run(["docker", "inspect", "--format",
                   "{{.Name}} | {{.State.Status}} | {{if .State.Health}}{{.State.Health.Status}}{{else}}no healthcheck{{end}}",
                   args.name]))
    elif args.action == "logs":
        if args.output is None:
            fail("Container logs may contain secrets; use --output to save privately.")
        if args.lines < 1 or args.lines > 200:
            fail("Log tail must be between 1 and 200 lines.")
        if args.output.exists() or args.output.is_symlink():
            fail("Refusing to overwrite log output.")
        # stdout+stderr together is bounded after process completion.
        p = subprocess.run(["docker", "logs", "--tail", str(args.lines), args.name],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           check=False, timeout=15)
        if p.returncode != 0 or len(p.stdout) > 2 * 1024 * 1024:
            fail("Docker log capture failed or exceeded 2 MiB limit.")
        fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "wb") as dest:
            dest.write(p.stdout)
        print("Private log snapshot saved; may contain sensitive data:", args.output)


# Fixed, verified deployment identities; no arbitrary shell or container execution.
VERSION = "0.3.22-dev"
CATALOG = {
    "radicale": ("Radicale", ("goreecloud-radicale-radicale-1",)),
    "authentik": ("Authentik", ("goreecloud-authentik-server-1","goreecloud-authentik-worker-1","goreecloud-authentik-postgresql-1")),
    "ntfy": ("ntfy", ("goreecloud-ntfy-ntfy-1",)),
    "drive": ("GoreeCloud Drive", ("goreecloud-drive-backend-1","goreecloud-drive-web-1")),
    "stirling": ("Stirling-PDF", ("goreecloud-temp-stirling-pdf",)),
    "vaultwarden": ("Vaultwarden", ("goreecloud-temp-vaultwarden",)),
    "netbird": ("NetBird", ("goreecloud-netbird-server","goreecloud-netbird-dashboard","goreecloud-netbird-client")),
    "adguard": ("AdGuard Home", ("goreecloud-temp-adguard",)),
    "kopia": ("Kopia", ("goreecloud-kopia-kopia-1",)),
    "searxng": ("SearXNG", ("goreecloud-searxng-searxng-1","goreecloud-searxng-valkey-1")),
    "unbound": ("Unbound", ("goreecloud-temp-unbound",)),
    "caddy": ("Caddy", ("goreecloud-temp-caddy",)),
}
ALIASES = {"stirling-pdf":"stirling","adguard-home":"adguard","vault":"vaultwarden"}
def service_name(value):
    value = ALIASES.get(value, value)
    if value not in CATALOG:
        raise argparse.ArgumentTypeError("Unknown managed service")
    return value
# Each probe has fixed URL, host, expected status, and method.
PROBES = {
    "radicale": (("loopback web redirect","http://127.0.0.1:18523/",None,(302,)),),
    "authentik": (("loopback readiness","http://127.0.0.1:18590/-/health/ready/",None,(200,)),("loopback liveness","http://127.0.0.1:18590/-/health/live/",None,(200,))),
    "ntfy": (("loopback health","http://127.0.0.1:18580/v1/health",None,(200,)),("anonymous topic denial","http://127.0.0.1:18580/gc-qualification-forbidden/json?poll=1",None,(403,))),
    "drive": (("public page","https://drive.goreecloud.com/build.json",None,(200,)),("anonymous graph access","https://drive.goreecloud.com/graph/v1.0/me",None,(401,))),
    "stirling": (("HTTPS status","https://stirling-pdf.goreecloud.com/api/v1/info/status",None,(200,)),),
    "vaultwarden": (("HTTPS frontend","https://vault.goreecloud.com/",None,(200,)),),
    "netbird": (("HTTPS frontend","https://netbird.goreecloud.com/",None,(200,)),),
    "adguard": (("local control","http://127.0.0.1:3000/control/status",None,(200,401,403)),),
}
NATIVE = {
    "kopia": {"version": ("goreecloud-kopia-kopia-1",("kopia","--version"),True), "repository-status": ("goreecloud-kopia-kopia-1",("kopia","repository","status"),False)},
    "searxng": {"local-health": ("goreecloud-searxng-searxng-1",("python3","-c",'import urllib.request; r=urllib.request.urlopen("http://127.0.0.1:8080/healthz",timeout=5); assert r.status==200 and r.read(16)==b"OK"'),False)},
    "radicale": {"version": ("goreecloud-radicale-radicale-1",("/app/bin/python","/app/bin/radicale","--version"),True)},
    "authentik": {"database-ready": ("goreecloud-authentik-postgresql-1",("pg_isready","-U","authentik","-d","authentik"),False)},
    "ntfy": {"version": ("goreecloud-ntfy-ntfy-1",("ntfy","--version"),True)},
    "adguard": {"version": ("goreecloud-temp-adguard",("/opt/adguardhome/AdGuardHome","--version"),True)},
    "unbound": {"version": ("goreecloud-temp-unbound",("unbound","-V"),True),"validate": ("goreecloud-temp-unbound",("unbound-checkconf",),False)},
    "caddy": {"version": ("goreecloud-temp-caddy",("caddy","version"),True),"validate": ("goreecloud-temp-caddy",("caddy","validate","--config","/etc/caddy/Caddyfile","--adapter","caddyfile"),False)},
    "vaultwarden": {"version": ("goreecloud-temp-vaultwarden",("/vaultwarden","--version"),True)},
}
def managed_status(name):
    ok = True
    for container_name in CATALOG[name][1]:
        p = subprocess.run(["docker","inspect","--format","{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",container_name],capture_output=True,text=True,timeout=10)
        state,health = p.stdout.strip().split("|",1) if p.returncode == 0 and "|" in p.stdout else ("missing","unknown")
        print(f"{name} / {container_name}: {state}; health={health}")
        ok &= state=="running" and health in ("healthy","none")
    return ok
def managed_probe(label,url,host,expected):
    req = urllib.request.Request(url,headers={"Host":host} if host else {})
    try:
        with opener().open(req,timeout=8) as res:
            code=res.status
    except urllib.error.HTTPError as e:
        code=e.code
    except (OSError,urllib.error.URLError,TimeoutError):
        code=0
    ok=code in expected
    print(f"{'PASS' if ok else 'FAIL'} {label}: HTTP {code:03d}; expected {','.join(map(str,expected))}")
    return ok
def managed_native(name,action):
    if (name,action)==("kopia","snapshot-summary"):
        p=subprocess.run(["docker","exec","goreecloud-kopia-kopia-1","kopia","snapshot","list","--json","--max-results=1"],capture_output=True,timeout=35)
        if p.returncode or len(p.stdout)>2*1024*1024:
            fail("Kopia snapshot list failed or exceeded bound; output suppressed.")
        try:
            items=json.loads(p.stdout)
            if not isinstance(items,list) or any(not isinstance(x,dict) or not isinstance(x.get("source"),dict) for x in items):
                raise ValueError()
        except (ValueError,TypeError):
            fail("Kopia snapshot response invalid; output suppressed.")
        print(f"PASS kopia snapshot-summary: {len(items)} entries returned (at most one per source, not total snapshots); source details suppressed")
        return True
    if (name,action) in (("stirling","status"),("netbird","doctor")):
        exe,op = ("stirling-pdf","status") if name=="stirling" else ("gc-netbird","doctor")
        p=subprocess.run([str(Path.home()/".local/bin"/exe),op],capture_output=True,text=True,timeout=25)
        print(f"{'PASS' if p.returncode==0 else 'FAIL'} {name} {action}; exit {p.returncode}")
        return p.returncode==0
    if name=="authentik" and action=="version":
        image=run(["docker","inspect","--format","{{.Image}}","goreecloud-authentik-server-1"])
        version=run(["docker","image","inspect","--format",'{{index .Config.Labels "org.opencontainers.image.version"}}',image])
        if not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+[A-Za-z0-9.+-]*",version):fail("Authentik image version label unavailable or invalid.")
        print("Authentik "+version+" (running image metadata)")
        return True
    spec=NATIVE.get(name,{}).get(action)
    if not spec:
        fail("Native operation is not allowlisted; use service native-list.")
    container_name,argv,show_version=spec
    p=subprocess.run(["docker","exec",container_name,*argv],capture_output=True,text=True,timeout=35)
    if p.returncode:
        print(f"FAIL {name} {action}: exit {p.returncode}; raw output suppressed")
        return False
    if show_version:
        # Version-only allowlisted commands; never emit service IDs or configuration.
        lines=p.stdout.splitlines() or p.stderr.splitlines()
        if lines:
            print(lines[0][:200])
    print(f"PASS {name} {action}")
    return True
def managed_health(name):
    ok=managed_status(name)
    for spec in PROBES.get(name,()):
        ok=managed_probe(*spec) and ok
    for action in {"kopia":("repository-status",),"searxng":("local-health",),"authentik":("database-ready",),"unbound":("validate",),"caddy":("validate",)}.get(name,()):
        ok=managed_native(name,action) and ok
    return ok
def managed_action(args):
    name=args.name
    if args.action != "native" and args.operation is not None:fail("Unexpected operation argument.")
    if args.action=="catalog":
        if name is not None:fail("Catalog does not take a service name.")
        for n,(label,containers) in CATALOG.items():
            print(f"{n}: {label} ({len(containers)} containers)")
        return
    if args.action in ("status","health"):
        targets=tuple(CATALOG) if name is None else (name,)
        ok=True
        for n in targets:
            ok=(managed_status(n) if args.action=="status" else managed_health(n)) and ok
        if not ok:raise SystemExit(1)
        return
    if name is None:fail("Specify a managed service.")
    if args.action=="native-list":
        ops=list(NATIVE.get(name,{}))
        ops+= {"kopia":["snapshot-summary"],"stirling":["status"],"netbird":["doctor"],"authentik":["version"]}.get(name,[])
        print("\n".join(ops) or "No native operations allowlisted; use service health.")
    elif args.action=="native":
        if not args.operation:fail("Specify a native operation.")
        if not managed_native(name,args.operation):raise SystemExit(1)
    elif args.action=="logs":
        if not args.output or not args.component:fail("Provide --component and a new private --output file.")
        if args.component not in CATALOG[name][1]:fail("Component does not belong to this service.")
        container(argparse.Namespace(action="logs",name=args.component,output=args.output,lines=args.lines))
    else:
        fail("Unknown service operation.")


# Fixed application endpoints, explicit impact gates, no shell execution.
def validate_write(service,method,path,data_file,dry,confirm,delete,impact):
    if method not in WRITE_METHODS:
        if data_file:fail("Read operations must not include a request body.")
        return
    if service=="drive":
        parsed=urllib.parse.urlsplit(path)
        if parsed.query:fail("Mutation query parameters are not supported; use an explicit resource path.")
        p=urllib.parse.unquote(parsed.path)
        allowed=re.fullmatch(r"/graph/v1[.]0/(users|groups|drives|me/drives|permissions)(/[A-Za-z0-9_!@$.:~-]+){0,4}/?",p)
        if not allowed:fail("Use a supported Graph resource or dedicated WebDAV operation.")
        if method in ("POST","PUT","PATCH") and not data_file:fail("Provide a private JSON payload file.")
    if method=="DELETE" and not dry and not delete:fail("Deletion requires --confirm-delete.")
    if re.search(r"(?i)(users|groups|permissions|shares|roles|policy|policies|settings|workflows|bulk|admin|dns|config|storage_paths)",path) and not dry and not impact:
        fail("Identity, sharing, configuration and bulk changes require --confirm-impact.")
    if not dry and not confirm:fail("Writes require --confirm-write.")
    if data_file:
        if not data_file.is_file() or data_file.is_symlink() or data_file.stat().st_size>2*1024*1024:fail("Provide a regular non-symlink JSON file (maximum 2 MiB).")
        if not isinstance(json.loads(data_file.read_bytes()),dict):fail("JSON write payload must be an object.")
def lifecycle(args):
    if args.name in ("radicale","authentik","ntfy","kopia","searxng"):fail("Lifecycle operations not qualified; use the service-specific reviewed runbook.")
    if args.component not in CATALOG[args.name][1]:fail("Component does not belong to managed service.")
    fmt="{{.Id}}|{{.Name}}|{{.State.Status}}|{{index .Config.Labels \"com.docker.compose.project\"}}"
    before=run(["docker","inspect","--format",fmt,args.component]).split("|")
    if len(before)!=4 or before[1]!="/"+args.component or not before[3]:fail("Unable to establish exact managed container identity.")
    projects={"drive":"goreecloud-drive","stirling":"goreecloud-stirling","netbird":"goreecloud-netbird-peer" if args.component=="goreecloud-netbird-client" else "goreecloud-netbird-fresh"}
    if before[3]!=projects.get(args.name,"goreecloud-temp"):fail("Compose project identity mismatch.")
    print(f"Plan: {args.action} {args.name}/{args.component}; current state={before[2]}; project={before[3]}")
    if not args.apply:return
    if not args.confirm_downtime:fail("Lifecycle changes require --apply and --confirm-downtime.")
    if args.action in ("stop","restart") and before[2]!="running":fail("Target is not running.")
    if args.action=="start" and before[2] not in ("exited","created"):fail("Target is not stopped.")
    if args.name in ("caddy","netbird","adguard","unbound") and not args.confirm_impact:fail("Network service changes require --confirm-impact.")
    if run(["docker","inspect","--format",fmt,args.component]).split("|")!=before:fail("Container changed since preflight.")
    cmd=["docker",args.action]
    if args.action in ("stop","restart"):cmd+=["--time","30"]
    p=subprocess.run(cmd+[before[0]],capture_output=True,text=True,timeout=90)
    if p.returncode:fail("Lifecycle operation failed; inspect status before retrying.")
    state=run(["docker","inspect","--format","{{.State.Status}}",before[0]])
    expected="exited" if args.action=="stop" else "running"
    print(f"Observed state after {args.action}: {state}")
    if state!=expected:fail("Lifecycle state did not match expectation.")
    if args.action!="stop":
        print("Container started; verify full application health after readiness.")
# One bound for a file in either direction: an upload is read back whole.
FILE_LIMIT=64*1024*1024

def bounded_input(path,limit=FILE_LIMIT):
    fd=os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size>limit:fail("Input must be a regular file within 64 MiB.")
        data=f.read(limit+1)
        if len(data)>limit:fail("Input exceeds 64 MiB.")
    return data

# Safe existing-file operations: literal scoped paths, no caller-supplied encoding,
# a verified personal space, strong revision + file identity, and durable backup.
def scoped_dav_path(path):
    # The whole space belongs to GoreeCloud, so a path starts at its top.
    if not isinstance(path,str) or len(path)>2048 or any(ord(c)<32 or ord(c)==127 for c in path):
        fail("Invalid literal Drive path.")
    if any(c in path for c in "%?#\\") or "//" in path:
        fail("Encoded paths, query strings and ambiguous separators are refused.")
    parts=path.split("/")
    if len(parts)<5 or parts[:3]!=["","dav","spaces"]: fail("Use /dav/spaces/<personal-space>/<file>.")
    if parts[4]=="GoreeCloud": fail("Drive has no folder GoreeCloud. Leave it out: its content is at the top.")
    if not re.fullmatch(r"[A-Za-z0-9_!@$.:~-]+",parts[3]) or ".." in parts[3]:
        fail("Invalid space identifier.")
    if any(not p or p in (".","..") or p!=p.strip() for p in parts[4:]):
        fail("Invalid file path component.")
    return parts[3],urllib.parse.quote("/".join(parts),safe="/!@$.:~-")

def private_save(path,body):
    # No symlink or existing-file replacement. Restrict backups to an
    # owner-only directory, flush before any remote mutation.
    parent=path.parent
    st=parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
        fail("Output parent must be an existing owner-only 0700 directory.")
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY|getattr(os,"O_NOFOLLOW",0))
    try: os.fsync(fd)
    finally: os.close(fd)

def strong_tag(tag):
    return isinstance(tag,str) and re.fullmatch(r'"[A-Za-z0-9._:-]{1,160}"',tag) is not None

DAV_MAX_RESPONSE=FILE_LIMIT
PROCESSING_TRIES,PROCESSING_PAUSE=40,0.5
BOUNDED_SNAPSHOT_MAX=2*1024*1024
PERSONAL_SPACE_MAX=1024*1024

def dav_exchange(method,path,cfg,body=None,headers=None,allow_not_found=False,*,response_limit=DAV_MAX_RESPONSE,_tries=0):
    if type(response_limit) is not int or not 1<=response_limit<=DAV_MAX_RESPONSE:
        fail("Invalid response limit.")
    store=cfg.get("_store","drive"); label=STORES[store]
    h={"Authorization":authorization(store,cfg),
       "Accept":"application/octet-stream","User-Agent":"GoreeCloud-service-cli/0.3.7"}
    h.update(headers or {})
    req=urllib.request.Request(SERVICES[store][0]+path,data=body,headers=h,method=method)
    try:
        with opener().open(req,timeout=30) as resp:
            # Only the opt-in mode tightens legacy HTTP framing semantics.
            # Reject a declared oversize/truncated body and ambiguous framing.
            declared=None
            if response_limit!=DAV_MAX_RESPONSE:
                lengths=resp.headers.get_all("Content-Length", [])
                encodings=resp.headers.get_all("Transfer-Encoding", [])
                if lengths:
                    if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,10}",lengths[0]) or encodings:
                        fail(f"{label} response framing refused.")
                    declared=int(lengths[0])
                    if declared>response_limit:
                        fail(f"{label} response exceeds operation limit.")
                if encodings and (len(encodings)!=1 or encodings[0].lower()!="chunked"):
                    fail(f"{label} response framing refused.")
            # Limit the actual body read, not merely the saved output.
            data=resp.read(response_limit+1)
            if len(data)>response_limit: fail(f"{label} response exceeds operation limit.")
            if declared is not None and len(data)!=declared:
                fail(f"{label} response length mismatch.")
            return resp.status,resp.headers,data
    except urllib.error.HTTPError as e:
        e.close()
        if allow_not_found and e.code==404:
            return 404,e.headers,b""
        # Drive answers 425 while it still works on a finished upload. Reading again is
        # harmless, and nothing is written a second time.
        if e.code==425 and method in ("GET","HEAD","PROPFIND") and _tries<PROCESSING_TRIES:
            time.sleep(PROCESSING_PAUSE)
            return dav_exchange(method,path,cfg,body,headers,allow_not_found,response_limit=response_limit,_tries=_tries+1)
        fail(f"{label} returned HTTP {e.code}; no automatic retry. Inspect current revision.")
    except (OSError,ValueError,urllib.error.URLError,TimeoutError,http.client.HTTPException):
        fail(f"{label} transport failed; write outcome may be uncertain. Inspect current revision; do not retry blindly.")

def opened_space(space,cfg,*,response_limit):
    # A program account works in the one space whose owner let it in. More than one, for
    # example that of a person by mistake, stops it before it reads or writes anything.
    ask=lambda path:json.loads(dav_exchange("GET",path,cfg,headers={"Accept":"application/json"},response_limit=response_limit)[2])
    try:
        me=ask("/graph/v1.0/me")["id"]
        foreign=[x["id"] for x in ask("/graph/v1.0/me/drives")["value"] if x["driveType"]!="virtual" and not (x["driveType"]=="personal" and x["owner"]["user"]["id"]==me)]
        if not isinstance(me,str) or not me: raise ValueError()
    except (ValueError,KeyError,TypeError,AttributeError):
        fail("The spaces of the program account could not be validated.")
    if foreign!=[space]: fail("The program account has to be let into exactly this one space, and no other.")

def opened_drives(cfg):
    # The one document store, for clients that have to find it. The own
    # empty space of the program account is left out, and more than one store is refused.
    ask=lambda path:json.loads(dav_exchange("GET",path,cfg,headers={"Accept":"application/json"},response_limit=DAV_MAX_RESPONSE)[2])
    try:
        me=ask("/graph/v1.0/me")["id"]
        found=[x for x in ask("/graph/v1.0/me/drives")["value"] if x["driveType"]!="virtual" and not (x["driveType"]=="personal" and x["owner"]["user"]["id"]==me)]
        if not isinstance(me,str) or not me: raise ValueError()
    except (ValueError,KeyError,TypeError,AttributeError):
        fail("The spaces of the program account could not be validated.")
    if len(found)!=1: fail("The program account has to be let into exactly one space, and no other.")
    return {"value":[{"id":found[0]["id"],"driveType":found[0]["driveType"]}]}

def list_store(args):
    if args.output and (args.output.exists() or args.output.is_symlink()): fail("Refusing to overwrite output.")
    if args.dry_run: print("Dry run passed: the list of the document store; no request sent."); return
    if not args.output: fail("The list of spaces needs a new private --output file.")
    private_save(args.output,json.dumps(opened_drives(store_credential("drive"))).encode())
    print("HTTP 200; saved private output to "+str(args.output))

def dav_revision(headers,space):
    tag=headers.get("ETag")
    fileid=headers.get("OC-FileId")
    if not strong_tag(tag) or not isinstance(fileid,str) or not re.fullmatch(re.escape(space)+r"![A-Za-z0-9_-]{1,128}",fileid):
        fail("Server did not return a strong revision and stable file identity.")
    return tag,fileid

def safe_existing(args):
    space,path=scoped_dav_path(args.path)
    if args.action=="snapshot":
        if not args.output or args.input or args.backup or args.expected_etag or args.expected_id:
            fail("Snapshot requires only --path and a new --output file.")
    else:
        if not args.input or not args.backup or args.output or not strong_tag(args.expected_etag) or not args.expected_id or not re.fullmatch(re.escape(space)+r"![A-Za-z0-9_-]{1,128}",args.expected_id):
            fail("Replace requires --input, --backup, --expected-etag and --expected-id from snapshot.")
        if args.input.resolve()==args.backup.resolve(): fail("Backup must differ from input.")
        if not args.dry_run and not args.confirm_write: fail("Replace requires --confirm-write.")
        data=bounded_input(args.input)
        if not data: fail("Empty replacement refused.")
    dest=args.output if args.action=="snapshot" else args.backup
    if dest.exists() or dest.is_symlink(): fail("Refusing to overwrite output or backup.")
    st=dest.parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
        fail("Output parent must be owner-only 0700.")
    if args.dry_run:
        print("Dry run: scoped path and local arguments validated; no network access or write.")
        return
    cfg=store_credential(args.service)
    limit=getattr(args,"max_bytes",None)
    if limit is not None:
        opened_space(space,cfg,response_limit=PERSONAL_SPACE_MAX)
        status,h,old=dav_exchange("GET",path,cfg,response_limit=limit)
    else:
        opened_space(space,cfg,response_limit=DAV_MAX_RESPONSE)
        status,h,old=dav_exchange("GET",path,cfg)
    if status!=200: fail("Expected existing file.")
    tag,fileid=dav_revision(h,space)
    if args.action=="snapshot":
        private_save(dest,old)
        print(json.dumps({"etag":tag,"file_id":fileid,"sha256":hashlib.sha256(old).hexdigest(),"size":len(old)}))
        return
    if tag!=args.expected_etag or fileid!=args.expected_id:
        fail("Revision or file identity changed. No write sent; take a fresh snapshot.")
    private_save(dest,old)
    if old==data:
        print("No change needed; original backup saved.")
        return
    # Server enforces If-Match atomically; never use "*" or delete/recreate.
    status,h,_=dav_exchange("PUT",path,cfg,data,{"If-Match":tag,"Content-Type":"application/octet-stream"})
    if status not in (200,204): fail("Unexpected replace status; inspect current revision; backup retained.")
    newtag,newid=dav_revision(h,space)
    status,h,readback=dav_exchange("GET",path,cfg)
    readtag,readid=dav_revision(h,space)
    if status!=200 or newid!=fileid or readid!=fileid or newtag==tag or readtag!=newtag or readback!=data:
        fail("Replacement readback/identity mismatch; backup retained. No automatic rollback.")
    print(json.dumps({"status":"verified","etag":readtag,"file_id":readid,"sha256":hashlib.sha256(readback).hexdigest(),"size":len(readback),"backup_sha256":hashlib.sha256(old).hexdigest()}))

def scoped_directory(path):
    # Validate the root by appending a sentinel; permit it only for listing.
    if not isinstance(path,str): fail("Directory path required.")
    space,encoded=scoped_dav_path(path+"/gc-list-sentinel")
    return space,encoded.rsplit("/",1)[0]

def directory_entries(encoded,xml):
    from xml.etree import ElementTree as ET
    if len(xml)>2*1024*1024 or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        fail("Directory response exceeds safe parsing bounds.")
    ns={"d":"DAV:"}
    try:
        root=ET.fromstring(xml)
        if root.tag!="{DAV:}multistatus": raise ValueError()
        rows=root.findall("d:response",ns)
        if not 1<=len(rows)<=257: raise ValueError()
        base=urllib.parse.unquote(encoded,errors="strict").rstrip("/")
        seen=set(); result=[]; parent=False
        for row in rows:
            href=row.findtext("d:href",namespaces=ns)
            if not href or not href.startswith("/") or href.startswith("//") or any(c in href for c in "?#") or re.search(r"%(?![0-9A-Fa-f]{2})",href):
                raise ValueError()
            decoded=urllib.parse.unquote(href,errors="strict").rstrip("/")
            if decoded in seen: raise ValueError()
            seen.add(decoded)
            props=[p.find("d:prop",ns) for p in row.findall("d:propstat",ns) if re.fullmatch(r"HTTP/1[.][01] 200(?: .*)?",p.findtext("d:status",default="",namespaces=ns))]
            if len(props)!=1 or props[0] is None: raise ValueError()
            typ=props[0].find("d:resourcetype",ns)
            if typ is None: raise ValueError()
            kind="folder" if typ.find("d:collection",ns) is not None else "file"
            if decoded==base:
                if kind!="folder": raise ValueError()
                parent=True;continue
            if not decoded.startswith(base+"/"): raise ValueError()
            name=decoded[len(base)+1:]
            if not name or "/" in name or name in (".","..") or name.strip()!=name or len(name)>512 or any(ord(c)<32 or ord(c)==127 or c in "\\%?#" for c in name): raise ValueError()
            result.append({"name":name,"type":kind})
        if not parent: raise ValueError()
        return sorted(result,key=lambda x:(x["type"],x["name"]))
    except (ET.ParseError,ValueError,UnicodeError):
        fail("Unrecognized or out-of-scope directory response; nothing returned.")

def list_directory(args):
    if args.service not in STORES or any((args.input,args.backup,args.expected_etag,args.expected_id,args.confirm_write,args.confirm_delete,args.accept_nonatomic_create,args.accept_nonatomic_delete)):
        fail("Directory listing is a read-only Drive operation.")
    space,path=scoped_directory(args.path)
    if args.dry_run:
        print("Dry run: scoped directory validated; no network request.")
        return
    if not args.output: fail("Directory listing requires a new private --output file.")
    if args.output.exists() or args.output.is_symlink(): fail("Refusing to overwrite output.")
    cfg=store_credential(args.service)
    opened_space(space,cfg,response_limit=DAV_MAX_RESPONSE)
    status,_,xml=dav_exchange("PROPFIND",path,cfg,headers={"Depth":"1"})
    if status!=207: fail("Directory listing failed.")
    rows=directory_entries(path,xml)
    body=(json.dumps({"entries":rows,"depth":1,"count":len(rows)},ensure_ascii=False)+"\n").encode()
    if len(body)>131072: fail("Directory listing too large.")
    private_save(args.output,body)
    print("Verified scoped direct-child directory listing saved privately.")

def rename_file(args):
    """Rename one file in its existing parent without replacing another item."""
    import unicodedata
    space,path=scoped_dav_path(args.path or "")
    name=args.new_name
    if (not isinstance(name,str) or not name or name in (".","..")
            or name!=name.strip() or any(c in name for c in "/\\%?#")
            or any(ord(c)<32 or ord(c)==127 for c in name)
            or len(name.encode("utf-8"))>255):
        fail("Provide a literal new filename, not a path (maximum 255 UTF-8 bytes).")
    parent,source=args.path.rsplit("/",1)
    key=lambda value:unicodedata.normalize("NFC",value).casefold()
    if key(source)==key(name):
        fail("Identical, case-only or normalization-only renames are refused.")
    _,destination=scoped_dav_path(parent+"/"+name)
    _,directory=scoped_directory(parent)
    if (args.input or args.output or not args.backup or args.confirm_delete
            or args.accept_nonatomic_delete or args.accept_nonatomic_create
            or not strong_tag(args.expected_etag) or not args.expected_id
            or not re.fullmatch(re.escape(space)+r"![A-Za-z0-9_-]{1,128}",args.expected_id)):
        fail("Rename requires --new-name, --backup, --expected-etag and --expected-id from snapshot.")
    if args.backup.exists() or args.backup.is_symlink():
        fail("Refusing to overwrite backup.")
    st=args.backup.parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
        fail("Backup parent must be owner-only 0700.")
    if args.dry_run:
        print("Dry run: scoped same-directory rename and local arguments validated; no network access or write.")
        return
    if not args.confirm_write or not args.accept_nonatomic_rename:
        fail("Rename requires --confirm-write and --accept-nonatomic-rename; source revision protection is not atomic.")
    cfg=store_credential(args.service)
    opened_space(space,cfg,response_limit=DAV_MAX_RESPONSE)
    def check_directory():
        status,_,body=dav_exchange("PROPFIND",directory,cfg,headers={"Depth":"1"},response_limit=2*1024*1024)
        if status!=207:
            fail("Rename refused: directory listing failed.")
        entries=directory_entries(directory,body)
        originals=[entry for entry in entries if key(entry["name"])==key(source)]
        if originals!=[{"name":source,"type":"file"}]:
            fail("Rename refused: source is not one unambiguous regular file.")
        if any(key(entry["name"])==key(name) for entry in entries):
            fail("Rename refused: destination already exists.")
    def read_source():
        status,h,body=dav_exchange("GET",path,cfg)
        if status!=200 or dav_revision(h,space)!=(args.expected_etag,args.expected_id):
            fail("Rename refused: source revision or file identity changed.")
        return body
    check_directory()
    old=read_source()
    private_save(args.backup,old)
    # Recheck after durable backup; the server has not qualified atomic
    # source If-Match enforcement on MOVE. Never retry or undo automatically.
    check_directory()
    exists,_,_=dav_exchange("GET",destination,cfg,allow_not_found=True)
    if exists!=404 or read_source()!=old:
        fail("Rename refused: destination exists or source changed; backup retained.")
    status,_,_=dav_exchange("MOVE",path,cfg,headers={
        "Destination":SERVICES[args.service][0]+destination,
        "Overwrite":"F","If-Match":args.expected_etag})
    if status!=201:
        fail("Unexpected rename response; inspect both paths; backup retained.")
    gone,_,_=dav_exchange("GET",path,cfg,allow_not_found=True)
    result,h,actual=dav_exchange("GET",destination,cfg)
    tag,fileid=dav_revision(h,space)
    if gone!=404 or result!=200 or fileid!=args.expected_id or actual!=old:
        fail("Rename readback/identity mismatch; inspect both paths; backup retained. No automatic rollback.")
    print(json.dumps({"status":"verified_renamed","http_status":status,"etag":tag,
                      "file_id":fileid,"sha256":hashlib.sha256(actual).hexdigest(),
                      "size":len(actual),"backup_sha256":hashlib.sha256(old).hexdigest(),
                      "atomic":False}))


def exclusive_parent(space, encoded, cfg):
    # Resolve the exact requested directory, not an arbitrary caller-supplied ID.
    from xml.etree import ElementTree as ET
    query = b'<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><d:resourcetype/><oc:fileid/></d:prop></d:propfind>'
    status, _, body = dav_exchange("PROPFIND", encoded, cfg, query,
        {"Depth":"0", "Content-Type":"application/xml"}, response_limit=131072)
    try:
        if status != 207 or b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
            raise ValueError()
        root = ET.fromstring(body)
        ns = {"d":"DAV:", "oc":"http://owncloud.org/ns"}
        rows = root.findall("d:response", ns)
        if root.tag != "{DAV:}multistatus" or len(rows) != 1:
            raise ValueError()
        row = rows[0]
        href = row.findtext("d:href", namespaces=ns)
        if not href or not href.startswith("/") or href.startswith("//") or any(c in href for c in "?#") or re.search(r"%(?![0-9A-Fa-f]{2})", href):
            raise ValueError()
        if urllib.parse.unquote(href, errors="strict").rstrip("/") != urllib.parse.unquote(encoded, errors="strict").rstrip("/"):
            raise ValueError()
        props = [x.find("d:prop", ns) for x in row.findall("d:propstat", ns)
                 if re.fullmatch(r"HTTP/1[.][01] 200(?: .*)?", x.findtext("d:status", default="", namespaces=ns))]
        if len(props) != 1 or props[0] is None or props[0].find("d:resourcetype/d:collection", ns) is None:
            raise ValueError()
        ids = props[0].findall("oc:fileid", ns)
        if len(ids) != 1 or ids[0].text is None:
            raise ValueError()
        parent = ids[0].text
        if parent == space and encoded == "/dav/spaces/" + space:
            return parent
        if not re.fullmatch(re.escape(space) + r"![A-Za-z0-9_-]{1,128}", parent):
            raise ValueError()
        return parent
    except (ET.ParseError, ValueError, UnicodeError):
        fail("Drive parent identity could not be verified.")

def exclusive_receipt(raw, size):
    # Older servers may acknowledge an ordinary session but must never
    # receive file bytes through this operation.
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError()
            result[k] = v
        return result
    try:
        v = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if (not isinstance(v, dict) or set(v) != {"uploadUrl","protocol","uploadLength"}
                or v["protocol"] != "tus" or type(v["uploadLength"]) is not int
                or v["uploadLength"] != size or not isinstance(v["uploadUrl"], str)
                or len(v["uploadUrl"]) > 8198
                or not re.fullmatch(r"/data/[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", v["uploadUrl"])):
            raise ValueError()
        return v["uploadUrl"]
    except (ValueError, UnicodeError, TypeError):
        fail("Drive exclusive admission not confirmed; no file bytes sent. Inspect destination before retry.")

def exclusive_data(method, capability, body=None, offset=None):
    # Capability is sensitive, same-origin, memory-only; no Identity bearer
    # or redirects. Do not surface urllib exceptions containing the URL.
    headers = {"Tus-Resumable":"1.0.0"}
    if method == "PATCH":
        headers.update({"Content-Type":"application/offset+octet-stream","Upload-Offset":str(offset)})
    req = urllib.request.Request(SERVICES["drive"][0] + capability, data=body, headers=headers, method=method)
    try:
        with opener().open(req, timeout=30) as resp:
            if resp.read(1025):
                fail("Unexpected Drive transfer response; inspect destination before retry.")
            return resp.status, resp.headers
    except urllib.error.HTTPError as e:
        e.close()
        fail(f"Drive transfer returned HTTP {e.code}; inspect destination before retry. No fallback.")
    except (OSError, ValueError, urllib.error.URLError, TimeoutError, http.client.HTTPException):
        fail("Drive transfer outcome uncertain; inspect destination before retry. No fallback.")

def exclusive_header(headers, key, value):
    return headers.get_all(key, []) == [value]

def create_exclusive(args):
    import unicodedata
    if (args.service != "drive" or not args.input or args.output or args.backup
            or args.expected_etag or args.expected_id or args.confirm_delete
            or args.accept_nonatomic_create or args.accept_nonatomic_delete):
        fail("Create requires only a scoped path, input and explicit write confirmation.")
    space, path = scoped_dav_path(args.path or "")
    if not re.fullmatch(r"[A-Za-z0-9_.@+-]{1,512}\$[A-Za-z0-9_.@+-]{1,512}", space):
        fail("Invalid exclusive upload space identity.")
    name = args.path.rsplit("/",1)[1]
    if (len(name.encode("utf-8")) > 255 or unicodedata.normalize("NFC",name) != name
            or name.endswith(".") or any(c in name for c in '<>:"|*')
            or any(unicodedata.category(c) in ("Cc","Cf","Cs") or c == "\ufffd" for c in name)
            or re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])($|\.)",name)
            or re.search(r"-chunking-\w+-[0-9]+-[0-9]+$",name)):
        fail("Invalid portable exclusive upload name.")
    body = bounded_input(args.input)
    if not body:
        fail("Exclusive creation currently requires nonempty content.")
    if args.dry_run:
        print("Dry run: exclusive Drive creation validated locally; no request sent.")
        return
    if not args.confirm_write:
        fail("Create requires --confirm-write.")
    cfg = store_credential("drive")
    opened_space(space,cfg,response_limit=DAV_MAX_RESPONSE)
    _, parent_path = scoped_directory(args.path.rsplit("/",1)[0])
    parent = exclusive_parent(space,parent_path,cfg)
    status,_,_ = dav_exchange("GET",path,cfg,allow_not_found=True)
    if status != 404:
        fail("Create refused: target already exists.")
    quote = lambda value: urllib.parse.quote(value,safe="")
    session = "/graph/v1.0/drives/"+quote(space)+"/items/"+quote(parent)+"/createUploadSession"
    payload = json.dumps({"item":{"name":name,"fileSize":len(body),"@microsoft.graph.conflictBehavior":"fail"}},ensure_ascii=False,separators=(",",":")).encode()
    status,headers,raw = dav_exchange("POST",session,cfg,payload,
        {"If-None-Match":"*","Content-Type":"application/json","Accept":"application/json"}, response_limit=16384)
    if status != 200 or not re.match(r"^application/json(?:\s*;|$)", headers.get("Content-Type",""), re.I):
        fail("Drive exclusive admission not confirmed; no file bytes sent.")
    capability = exclusive_receipt(raw,len(body))
    if exclusive_parent(space,parent_path,cfg) != parent:
        fail("Drive parent changed; no file bytes sent.")
    status,headers = exclusive_data("HEAD",capability)
    if (status != 200 or not exclusive_header(headers,"Tus-Resumable","1.0.0")
            or not exclusive_header(headers,"Upload-Length",str(len(body)))
            or not exclusive_header(headers,"Upload-Offset","0")):
        fail("Drive exclusive session state not confirmed; no file bytes sent.")
    receipt = None
    for start in range(0,len(body),1024*1024):
        part = body[start:start+1024*1024]
        status,headers = exclusive_data("PATCH",capability,part,start)
        ids = headers.get_all("OC-FileId",[])
        if (status != 204 or not exclusive_header(headers,"Tus-Resumable","1.0.0")
                or not exclusive_header(headers,"Upload-Offset",str(start+len(part)))
                or len(ids)!=1 or not re.fullmatch(re.escape(space)+r"![A-Za-z0-9_-]{1,128}",ids[0])
                or ids[0]==parent or (receipt is not None and ids[0]!=receipt)):
            fail("Drive exclusive transfer receipt not confirmed; inspect destination before retry.")
        receipt = ids[0]
    status,headers,actual = dav_exchange("GET",path,cfg)
    tag,fileid = dav_revision(headers,space)
    if status!=200 or fileid!=receipt or actual!=body or exclusive_parent(space,parent_path,cfg)!=parent:
        fail("Drive creation readback mismatch; inspect destination before retry.")
    print(json.dumps({"status":"verified_created","contract":"exclusive-tus-v1","etag":tag,
                      "file_id":fileid,"sha256":hashlib.sha256(actual).hexdigest(),
                      "size":len(actual),"atomic":True,"atomic_scope":"destination-no-overwrite"}))


# Bounded flat-folder rename. Keep file rename semantics unchanged.
FOLDER_CHILD_LIMIT=64
FOLDER_FILE_LIMIT=2*1024*1024
FOLDER_TOTAL_LIMIT=8*1024*1024
FOLDER_MANIFEST_LIMIT=12*1024*1024

def folder_identity(space,path,cfg,collection=True):
    from xml.etree import ElementTree as ET
    status,_,body=dav_exchange("PROPFIND",path,cfg,headers={"Depth":"0"},response_limit=2*1024*1024)
    if status!=207 or b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        fail("Folder identity response refused.")
    try:
        ns={"d":"DAV:","oc":"http://owncloud.org/ns"}
        root=ET.fromstring(body)
        rows=root.findall("d:response",ns)
        if root.tag!="{DAV:}multistatus" or len(rows)!=1: raise ValueError()
        href=rows[0].findtext("d:href",namespaces=ns)
        if (not href or not href.startswith("/") or href.startswith("//") or
                any(c in href for c in "?#") or re.search(r"%(?![0-9A-Fa-f]{2})",href) or
                urllib.parse.unquote(href,errors="strict").rstrip("/")!=urllib.parse.unquote(path,errors="strict").rstrip("/")):
            raise ValueError()
        props=[p.find("d:prop",ns) for p in rows[0].findall("d:propstat",ns)
               if re.fullmatch(r"HTTP/1[.][01] 200(?: .*)?",p.findtext("d:status",default="",namespaces=ns))]
        if len(props)!=1 or props[0] is None: raise ValueError()
        prop=props[0]
        kind=prop.find("d:resourcetype",ns)
        if kind is None or (kind.find("d:collection",ns) is not None)!=collection: raise ValueError()
        tag=prop.findtext("d:getetag",namespaces=ns)
        fid=prop.findtext("oc:id",namespaces=ns)
        perms=prop.findtext("oc:permissions",namespaces=ns)
        if (not strong_tag(tag) or not isinstance(fid,str) or
                not re.fullmatch(re.escape(space)+r"![A-Za-z0-9_-]{1,128}",fid) or
                not isinstance(perms,str) or not re.fullmatch(r"[A-Za-z]{1,64}",perms)):
            raise ValueError()
        return {"etag":tag,"id":fid,"permissions":perms}
    except (ET.ParseError,ValueError,UnicodeError):
        fail("Unrecognized or out-of-scope folder identity.")

def folder_listing(path,cfg):
    status,_,body=dav_exchange("PROPFIND",path,cfg,headers={"Depth":"1"},response_limit=2*1024*1024)
    if status!=207: fail("Folder listing refused.")
    return directory_entries(path,body)

def folder_manifest(literal,space,path,parent,cfg):
    parent_id=folder_identity(space,parent,cfg)
    ident=folder_identity(space,path,cfg)
    rows=folder_listing(path,cfg)
    if len(rows)>FOLDER_CHILD_LIMIT or any(r["type"]!="file" for r in rows):
        fail("Only flat folders of at most 64 files are supported.")
    import unicodedata
    names=[unicodedata.normalize("NFC",r["name"]).casefold() for r in rows]
    if len(set(names))!=len(names): fail("Ambiguous child names.")
    children=[]; total=0; ids={ident["id"],parent_id["id"]}
    for row in rows:
        _,child=scoped_dav_path(literal+"/"+row["name"])
        status,h,body=dav_exchange("GET",child,cfg,response_limit=FOLDER_FILE_LIMIT)
        if status!=200: fail("Folder child read refused.")
        tag,fid=dav_revision(h,space)
        meta=folder_identity(space,child,cfg,collection=False)
        if (meta["etag"],meta["id"])!=(tag,fid): fail("Child identity or revision changed.")
        total+=len(body)
        if total>FOLDER_TOTAL_LIMIT or fid in ids: fail("Folder backup bound or duplicate identity.")
        ids.add(fid)
        children.append({"name":row["name"],"id":fid,"etag":tag,
                         "sha256":hashlib.sha256(body).hexdigest(),"permissions":meta["permissions"],
                         "body":base64.b64encode(body).decode("ascii")})
    if (folder_listing(path,cfg)!=rows or folder_identity(space,path,cfg)!=ident or
            folder_identity(space,parent,cfg)["id"]!=parent_id["id"]):
        fail("Folder changed during snapshot; inspect and retry only after review.")
    return {"schema":1,"path":literal,"parent_id":parent_id["id"],"folder":ident,"children":children}

def folder_bytes(manifest):
    return (json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")

def folder_content(manifest):
    # A same-parent MOVE may update revision tags, never IDs or contents.
    return (manifest["parent_id"],manifest["folder"]["id"],manifest["folder"]["permissions"],
            [(x["name"],x["id"],x["sha256"],x["permissions"],x["body"]) for x in manifest["children"]])

def folder_operation(args):
    import unicodedata
    space,path=scoped_dav_path(args.path or "")
    parent_literal,source=args.path.rsplit("/",1)
    _,parent=scoped_directory(parent_literal)
    if (args.service!="drive" or args.expected_etag or args.expected_id or args.confirm_delete or
            args.accept_nonatomic_create or args.accept_nonatomic_delete or getattr(args,"max_bytes",None)):
        fail("Invalid folder operation arguments.")
    key=lambda s:unicodedata.normalize("NFC",s).casefold()
    snap=args.action=="folder-snapshot"
    if snap:
        if (not args.output or args.input or args.backup or args.new_name is not None or
                args.confirm_write or args.accept_nonatomic_rename or args.expected_sha256):
            fail("Folder snapshot requires only --path and --output.")
        output=args.output
    else:
        name=args.new_name
        if (not isinstance(name,str) or not name or name in (".","..") or name!=name.strip() or
                any(c in name for c in "/\\%?#") or any(ord(c)<32 or ord(c)==127 for c in name) or
                len(name.encode("utf-8"))>255 or key(name)==key(source)):
            fail("Provide a distinct literal same-parent folder name.")
        dest_literal=parent_literal+"/"+name
        _,dest=scoped_dav_path(dest_literal)
        if (not args.input or not args.backup or args.output or
                not re.fullmatch(r"[0-9a-f]{64}",args.expected_sha256 or "") or
                (not args.dry_run and not (args.confirm_write and args.accept_nonatomic_rename))):
            fail("Folder rename requires reviewed --input, --expected-sha256, new --backup and both write acknowledgements.")
        reviewed=bounded_input(args.input,FOLDER_MANIFEST_LIMIT)
        if hashlib.sha256(reviewed).hexdigest()!=args.expected_sha256:
            fail("Reviewed folder snapshot digest differs.")
        output=args.backup
    if output.exists() or output.is_symlink(): fail("Refusing to overwrite folder snapshot or backup.")
    st=output.parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
        fail("Output parent must be owner-only 0700.")
    if args.dry_run:
        print("Dry run: local folder operation arguments validated; no network.")
        return
    cfg=store_credential(args.service)
    opened_space(space,cfg,response_limit=PERSONAL_SPACE_MAX)
    def membership(before):
        rows=folder_listing(parent,cfg)
        if before:
            if [r for r in rows if key(r["name"])==key(source)]!=[{"name":source,"type":"folder"}]:
                fail("Source folder is not unambiguous.")
            if not snap and any(key(r["name"])==key(name) for r in rows):
                fail("Destination already exists.")
        else:
            if (any(key(r["name"])==key(source) for r in rows) or
                    [r for r in rows if key(r["name"])==key(name)]!=[{"name":name,"type":"folder"}]):
                fail("Folder rename membership mismatch; inspect both paths.")
    membership(True)
    original=folder_manifest(args.path,space,path,parent,cfg)
    raw=folder_bytes(original)
    if len(raw)>FOLDER_MANIFEST_LIMIT: fail("Folder manifest exceeds bound.")
    if snap:
        private_save(output,raw)
        print(json.dumps({"sha256":hashlib.sha256(raw).hexdigest(),"files":len(original["children"])}))
        return
    if raw!=reviewed: fail("Source folder differs from reviewed snapshot; no MOVE.")
    private_save(output,raw)
    membership(True)
    if folder_bytes(folder_manifest(args.path,space,path,parent,cfg))!=raw:
        fail("Source changed after backup; no MOVE.")
    membership(True)
    if folder_identity(space,parent,cfg)["id"]!=original["parent_id"]:
        fail("Parent changed; no MOVE.")
    # Backend atomic source revision enforcement remains unqualified.
    status,_,_=dav_exchange("MOVE",path,cfg,headers={"Destination":SERVICES["drive"][0]+dest,
                              "Overwrite":"F","If-Match":original["folder"]["etag"]})
    if status!=201: fail("Unexpected folder MOVE response; inspect both paths; no retry.")
    membership(False)
    gone,_,_=dav_exchange("PROPFIND",path,cfg,headers={"Depth":"0"},allow_not_found=True)
    if gone!=404: fail("Old folder path still resolves; inspect both paths.")
    actual=folder_manifest(dest_literal,space,dest,parent,cfg)
    if folder_content(actual)!=folder_content(original):
        fail("Folder identity, permissions or content mismatch; backup retained; no automatic rollback.")
    print(json.dumps({"status":"verified_folder_renamed","files":len(actual["children"]),
                      "backup_sha256":hashlib.sha256(raw).hexdigest(),"atomic":False}))



def transfer(args):
    if args.action in ("folder-snapshot","rename-folder"): return folder_operation(args)
    if getattr(args,"expected_sha256",None) is not None: fail("--expected-sha256 applies only to folder rename.")
    if args.action!="rename" and (getattr(args,"new_name",None) is not None or getattr(args,"accept_nonatomic_rename",False)):
        fail("Rename arguments apply only to a Drive rename.")
    limit=getattr(args,"max_bytes",None)
    if limit is not None and (args.service not in STORES or args.action!="snapshot" or
                              type(limit) is not int or not 1<=limit<=BOUNDED_SNAPSHOT_MAX):
        fail("--max-bytes is only for a Drive snapshot, between 1 and 2097152.")
    if args.action=="create": return create_exclusive(args)
    if args.action=="rename": return rename_file(args)
    if args.action=="list": return list_directory(args)
    if args.action in ("snapshot","replace"):
        if args.service not in STORES: fail("Snapshot and replace are for the document store only.")
        return safe_existing(args)
    if args.accept_nonatomic_create and not (args.service in STORES and args.action=="upload"):
        fail("Nonatomic creation acknowledgement applies only to a Drive upload.")
    if args.accept_nonatomic_delete and not (args.service in STORES and args.action=="delete"):
        fail("Nonatomic deletion acknowledgement applies only to a Drive delete.")
    if args.action!="delete" and (args.backup or args.expected_etag or args.expected_id):
        fail("Revision arguments require snapshot, replace or delete.")
    if args.output and (args.output.exists() or args.output.is_symlink()):fail("Refusing to overwrite output.")
    if args.service not in STORES: fail("Transfers are for the document store only.")
    space,path=scoped_dav_path(args.path or "")
    method={"upload":"PUT","mkdir":"MKCOL","download":"GET","delete":"DELETE"}[args.action]
    if method=="DELETE":
        if not args.backup or not strong_tag(args.expected_etag) or not args.expected_id or not re.fullmatch(re.escape(space)+r"![A-Za-z0-9_-]{1,128}",args.expected_id):
            fail("Delete requires a fresh snapshot ETag, file ID, and new private --backup file.")
        if args.backup.exists() or args.backup.is_symlink():
            fail("Refusing to overwrite deletion backup.")
        st=args.backup.parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
            fail("Backup parent must be owner-only 0700.")
        if not args.dry_run and not args.accept_nonatomic_delete:
            fail("Drive ignores stale DELETE ETags. Explicit --accept-nonatomic-delete required; avoid concurrent changes.")
    if args.action=="upload":
        if not args.dry_run and not args.accept_nonatomic_create:
            fail("Drive ignores the create-only condition. Explicit --accept-nonatomic-create required; avoid concurrent changes.")
        if not args.input:fail("Upload requires --input.")
        body=bounded_input(args.input)
    else:
        if args.input:fail("Unexpected input file.")
        body=None
    content_type="application/octet-stream";extra={"If-None-Match":"*"} if args.action=="upload" else {}
    if args.action=="download" and not args.output:fail("Download requires a new private output file.")
    if args.dry_run:
        print(f"Dry run: {args.service} {method}; input and fixed path validated; no request sent.")
        return
    if method!="GET" and not args.confirm_write:fail("Write requires --confirm-write.")
    if method=="DELETE" and not args.confirm_delete:fail("Deletion requires --confirm-delete.")
    cfg=store_credential(args.service)
    if args.service in STORES:
        opened_space(space,cfg,response_limit=DAV_MAX_RESPONSE)
        if method=="PUT":
            exists,_,_=dav_exchange("GET",path,cfg,allow_not_found=True)
            if exists!=404:
                fail("Create refused: target already exists.")
            status,_,_=dav_exchange("PUT",path,cfg,body,{"If-None-Match":"*","Content-Type":content_type})
            if status!=201:
                fail("Unexpected creation result; inspect state; no automatic retry.")
            read,h,actual=dav_exchange("GET",path,cfg)
            tag,fileid=dav_revision(h,space)
            if read!=200 or actual!=body:
                fail("Creation readback mismatch; inspect state.")
            print(json.dumps({"status":"verified_created","http_status":status,"etag":tag,"file_id":fileid,"sha256":hashlib.sha256(actual).hexdigest(),"atomic":False}))
            return
        if method=="DELETE":
            # The server ignores stale If-Match on DELETE. Restrict this
            # explicitly authorized operation to a single noncollection file.
            # This is a preflight check, not an atomic concurrency guarantee.
            from xml.etree import ElementTree as ET
            check,_,xml=dav_exchange("PROPFIND",path,cfg,headers={"Depth":"0"})
            try:
                responses=ET.fromstring(xml).findall("{DAV:}response")
                types=responses[0].findall(".//{DAV:}resourcetype") if len(responses)==1 else []
                file_only=len(types)==1 and types[0].find("{DAV:}collection") is None
            except (ValueError,ET.ParseError):
                file_only=False
            if check!=207 or not file_only:
                fail("Deletion refused: cannot verify a single noncollection file.")
            status,h,old=dav_exchange("GET",path,cfg)
            tag,fileid=dav_revision(h,space)
            if status!=200 or tag!=args.expected_etag or fileid!=args.expected_id:
                fail("Revision or file identity changed; no deletion sent.")
            private_save(args.backup,old)
            status,_,_=dav_exchange("DELETE",path,cfg,headers={"If-Match":tag})
            if status not in (200,204):
                fail("Unexpected deletion response; inspect current state; backup retained.")
            gone,_,_=dav_exchange("GET",path,cfg,allow_not_found=True)
            if gone!=404:
                fail("Deletion absence unverified; inspect current state; backup retained.")
            print(json.dumps({"status":"verified_absent","http_status":status,"readback_status":gone,"backup_sha256":hashlib.sha256(old).hexdigest(),"atomic":False}))
            return
    status=request(args.service,method,path,data=body,cfg=cfg,output=args.output,quiet=True,content_type=content_type,extra_headers=extra,transfer_mode=True)
    print(f"HTTP {status}; response suppressed; verify application state.")


def search_searxng(args):
    # Query content never appears on argv, in output summaries or in the URL.
    # Only the existing Mesh-protected HTTPS origin is supported.
    if not args.confirm_upstream:
        fail("Search may send query to upstream engines; require --confirm-upstream.")
    if args.output.exists() or args.output.is_symlink():
        fail("Refusing to overwrite output.")
    st=args.output.parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
        fail("Output parent must be owner-only 0700.")
    fd=os.open(args.query_file,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o600 or st.st_size>2048:
            fail("Query must be an owner-only 0600 regular file, maximum 2048 bytes.")
        raw=f.read(2049)
    try:
        query=raw.decode("utf-8").strip()
    except UnicodeError:
        fail("Query must be UTF-8.")
    if len(raw)>2048 or not query or any(ord(c)<32 or ord(c)==127 for c in query):
        fail("Invalid query.")
    # Use only the authorized host Mesh interface; retain hostname/SNI and CA verification.
    import http.client
    import socket
    try:
        ipcmd=shutil.which("ip")
        if not ipcmd: fail("NetBird interface discovery unavailable.")
        links=json.loads(subprocess.check_output([ipcmd,"-j","-4","addr","show","dev","wt0"],timeout=5))
        addresses=[a["local"] for link in links for a in link.get("addr_info",[]) if a.get("family")=="inet" and ipaddress.ip_address(a["local"]) in ipaddress.ip_network("100.73.0.0/16")]
        if len(addresses)!=1: fail("Expected one authorized VPS Mesh IPv4 address; no public fallback.")
        mesh=addresses[0]
        connection=http.client.HTTPSConnection("searxng.goreecloud.com",timeout=25,source_address=(mesh,0),context=ssl.create_default_context())
        connection._create_connection=lambda address,timeout,source_address: socket.create_connection((mesh,443),timeout,source_address)
        try:
            connection.request("POST","/search",body=urllib.parse.urlencode({"q":query,"format":"json"}).encode(),headers={"Accept":"application/json","Content-Type":"application/x-www-form-urlencoded"})
            resp=connection.getresponse()
            if resp.status!=200: fail(f"SearXNG HTTP {resp.status}; no retry or access-control bypass.")
            if resp.headers.get_content_type()!="application/json": fail("Unexpected search response; content suppressed.")
            body=resp.read(2*1024*1024+1)
        finally:
            connection.close()
        if len(body)>2*1024*1024:
            fail("Search response exceeds bound.")
        result=json.loads(body)
        if not isinstance(result,dict) or not isinstance(result.get("results"),list):
            fail("Invalid search response.")
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError,http.client.HTTPException):
        fail("SearXNG unavailable or invalid response; content suppressed.")
    private_save(args.output,body)
    print(f"Search response saved privately; {len(result['results'])} results returned; content suppressed.")

def main():
    argv=sys.argv[1:]
    ap = argparse.ArgumentParser(description="Local private VPS service CLI; no passwords on command line")
    ap.add_argument("--version", action="version", version="gc-services "+VERSION)
    sp = ap.add_subparsers(dest="command", required=True)
    p = sp.add_parser("service", help="Named service catalog, status, health, native commands and private logs")
    p.add_argument("action", choices=["catalog","status","health","native-list","native","logs"])
    p.add_argument("name", nargs="?", type=service_name)
    p.add_argument("operation", nargs="?")
    p.add_argument("--component")
    p.add_argument("--lines",type=int,default=50)
    p.add_argument("--output",type=Path)
    p = sp.add_parser("search", help="Explicit Mesh-protected search; private query and result files")
    p.add_argument("service", choices=["searxng"])
    p.add_argument("--query-file", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--confirm-upstream", action="store_true")
    sp.add_parser("list", help="List supported services and observed Docker containers")
    p = sp.add_parser("container", help="Read-only diagnostics for all installed Docker services")
    p.add_argument("action", choices=["list", "status", "logs"])
    p.add_argument("name", nargs="?")
    p.add_argument("--lines", type=int, default=50)
    p.add_argument("--output", type=Path, help="Private log file, non-overwriting 0600")
    sp.add_parser("doctor", help="Read-only public health, credentials present and Caddy syntax")
    for name, helptext in (("login", "Privately enroll a scoped credential"),
                            ("auth-check", "Validate an enrolled credential without revealing user data"),
                            ("logout", "Remove local credential; does not revoke the server key")):
        p = sp.add_parser(name, help=helptext)
        p.add_argument("service", choices=sorted(SERVICES) + ["stirling"])
    p = sp.add_parser("scoped-read", help="Fixed service-owned read-only summaries")
    p.add_argument("service",choices=["radicale","ntfy"])
    p.add_argument("operation",choices=["collections","latest-summary"])
    p = sp.add_parser("api", help="Authorized REST read or explicitly approved write")
    p.add_argument("service", choices=sorted(set(SERVICES)-SCOPED_READS) + ["stirling"])
    p.add_argument("method", choices=sorted(METHODS))
    p.add_argument("path")
    p.add_argument("--data-file", type=Path, help="Existing local JSON payload, not shell argument")
    p.add_argument("--output", type=Path, help="Create a new private output file (no overwrite)")
    p.add_argument("--show-data", action="store_true", help="Explicitly print potentially sensitive API response body")
    p.add_argument("--confirm-write", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="Check the proposed API call without sending or reading credentials")
    p.add_argument("--confirm-delete", action="store_true")
    p.add_argument("--confirm-impact", action="store_true")
    p = sp.add_parser("lifecycle",help="Preview or explicitly apply exact-container start/stop/restart")
    p.add_argument("action",choices=["start","stop","restart"])
    p.add_argument("name",type=service_name)
    p.add_argument("--component",required=True)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--confirm-downtime",action="store_true")
    p.add_argument("--confirm-impact",action="store_true")
    p = sp.add_parser("transfer",help="Scoped files of the document store, GoreeCloud Drive")
    p.add_argument("service",choices=sorted(STORES))
    p.add_argument("action",choices=["upload","download","mkdir","delete","snapshot","replace","list","rename","create","folder-snapshot","rename-folder"])
    p.add_argument("--input",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--path")
    p.add_argument("--backup",type=Path)
    p.add_argument("--expected-etag")
    p.add_argument("--expected-id")
    p.add_argument("--expected-sha256",help="Reviewed folder snapshot SHA-256")
    p.add_argument("--dry-run",action="store_true")
    p.add_argument("--confirm-write",action="store_true")
    p.add_argument("--confirm-delete",action="store_true")
    p.add_argument("--accept-nonatomic-delete",action="store_true")
    p.add_argument("--accept-nonatomic-create",action="store_true")
    p.add_argument("--new-name",help="Literal replacement filename in the same directory")
    p.add_argument("--accept-nonatomic-rename",action="store_true")
    p.add_argument("--max-bytes",type=int,help="Opt-in Drive snapshot response bound (1–2097152 bytes)")
    p = sp.add_parser("caddy", help="Caddy syntax, route names, or guarded live reload")
    p.add_argument("action", choices=["routes", "validate", "reload"])
    p.add_argument("--confirm-write", action="store_true")
    args = ap.parse_args()
    if args.command == "api" and args.service == "drive" and args.method == "GET" and args.path == "/graph/v1.0/me/drives" and not args.data_file: return list_store(args)
    if args.command == "scoped-read":
        if (args.service,args.operation) not in (("radicale","collections"),("ntfy","latest-summary")):fail("Operation is outside service scope.")
        print(json.dumps(scoped_read(args.service,credential(args.service),args.operation)))
    elif args.command == "search":
        search_searxng(args)
    elif args.command == "lifecycle":
        lifecycle(args)
    elif args.command == "transfer":
        transfer(args)
    elif args.command == "service":
        managed_action(args)
    elif args.command == "list":
        print("Managed service catalog:")
        managed_action(argparse.Namespace(action="catalog",name=None,operation=None))
        for n in sorted(SERVICES):
            print(n + (" (scoped read; enrollment required)" if n in SCOPED_READS else " (authenticated API)"))
        print("stirling (existing stirling-pdf CLI); caddy (Docker Caddyfile commands)")
        print(run(["docker", "ps", "--format", "{{.Names}} | {{.Status}}"]))
    elif args.command == "container":
        container(args)
    elif args.command == "doctor":
        for n, u in STATUS.items():
            http_status(n, u)
        http_status("adguard (auth expected)", "http://127.0.0.1:3000/control/status")
        for n in sorted(SERVICES):
            p = private_file(n)
            valid = p.is_file() and not p.is_symlink() and stat.S_IMODE(p.stat().st_mode) == 0o600
            print(n + " credential: " + ("present" if valid else "not enrolled"))
        try:
            caddy(argparse.Namespace(action="validate", confirm_write=False))
        except SystemExit as exc:
            print("Caddy validation failed:", exc)
    elif args.command in ("login", "auth-check", "logout"):
        if args.service == "stirling":
            print(run([str(Path.home() / ".local/bin" / "stirling-pdf"),
                       {"login": "login", "auth-check": "auth-check", "logout": "logout"}[args.command]]))
        elif args.command == "login":
            login(args)
        elif args.command == "auth-check" and args.service in SCOPED_READS:
            print(json.dumps(scoped_read(args.service,credential(args.service))))
        elif args.command == "auth-check":
            request(args.service, "GET", SERVICES[args.service][3],
                    cfg=credential(args.service), quiet=True)
            print("Authenticated API read succeeded; response content suppressed.")
        else:
            credential(args.service)
            private_file(args.service).unlink()
            print("Local credential deleted; server-issued access was NOT revoked.")
    elif args.command == "caddy":
        caddy(args)
    elif args.command == "api":
        if args.output and (args.output.exists() or args.output.is_symlink()):fail("Refusing to overwrite output.")
        if args.service != "stirling":
            checked_path(args.service, args.path)
        try:
            validate_write(args.service,args.method,args.path,args.data_file,args.dry_run,args.confirm_write,args.confirm_delete,args.confirm_impact)
        except (OSError,ValueError):fail("Invalid or unreadable JSON payload.")
        if args.dry_run:
            if args.service == "stirling":
                if args.method not in {"GET", "POST", "PUT", "PATCH", "DELETE"} or not args.path.startswith("/api/v1/") or ".." in args.path:
                    fail("Stirling dry-run path or method is invalid.")
            if args.method in {"GET", "HEAD"} and args.data_file:
                fail("GET and HEAD must not include a request body.")
            if args.data_file:
                if not args.data_file.is_file() or args.data_file.stat().st_size > 2 * 1024 * 1024:
                    fail("Payload must be an existing JSON file at most 2 MiB.")
                try:
                    json.loads(args.data_file.read_bytes())
                except ValueError:
                    fail("Payload is not valid JSON.")
            print("Dry run passed: fixed service origin, scoped path, optional JSON file validated; no request sent.")
            return
        if args.method in WRITE_METHODS and not args.confirm_write:
            fail("Writes require --confirm-write.")
        if args.method == "GET" and args.data_file:
            fail("GET must not include a request body.")
        if args.service == "stirling":
            if args.data_file or args.output:
                fail("Use 'stirling-pdf compress/merge' for PDF file processing.")
            if args.method == "HEAD":
                fail("Stirling wrapper does not support HEAD.")
            if not args.path.startswith("/api/v1/") or ".." in args.path or "://" in args.path or "#" in args.path or any(ord(ch) < 32 for ch in args.path):
                fail("Invalid Stirling API path.")
            api_response = run([str(Path.home() / ".local/bin" / "stirling-pdf"), "api", args.method, args.path])
            if args.show_data:
                print(api_response)
            else:
                print("Stirling API request succeeded; response body suppressed. Use --show-data for explicit output.")
        else:
            data = None
            if args.data_file:
                if not args.data_file.is_file() or args.data_file.stat().st_size > 2 * 1024 * 1024:
                    fail("Payload must be an existing JSON file at most 2 MiB.")
                data = args.data_file.read_bytes()
                try:
                    json.loads(data)
                except ValueError:
                    fail("Payload is not valid JSON.")
            status_code = request(args.service, args.method, args.path, data=data,
                    cfg=credential(args.service), output=args.output, quiet=not args.show_data)
            if not args.show_data and args.output is None:
                print(f"HTTP {status_code}; private response body suppressed. Use --show-data or --output.")

if __name__ == "__main__":
    main()
