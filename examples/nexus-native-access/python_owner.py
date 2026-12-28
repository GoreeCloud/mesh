"""Independent, single-connection-at-a-time Native Access owner conformance fixture.

Only disposable loopback endpoints, test certificates and a synthetic clock.
No Node authorization code, signing key, production service or network mutation.
"""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time

AUDIENCE = "fixture-alpha"
AUTHORITY = "fixture-process"
CAPABILITY = "fixture.alpha.status.read"
PREFIX = "/nexus/0.3/capabilities"
TARGET = PREFIX + "/" + CAPABILITY
DOMAIN = b"Nexus fixture owner snapshot v1\0"
BINDING = ("issuer", "subject", "owner", "fingerprint")
GRANT = BINDING + ("audience", "capability", "effect", "revoked", "notBefore", "expires")
SNAPSHOT = ("version", "authorityId", "audience", "nonce", "sequence", "epoch", "checkedAt", "enrollment", "grant")
DENIED = {"title": "Not found", "status": 404}
UNAVAILABLE = {"title": "Unavailable", "status": 503}
DESCRIPTOR = {"id": CAPABILITY, "operation": "read", "effect": "read-only"}
MAX_SAFE = 2**53 - 1
CLOCK = 1000  # same deterministic fixture clock as the issuer, not wall-clock policy


def require(condition):
    if not condition:
        raise ValueError("invalid fixture contract")


def integer(value):
    return type(value) is int and 0 <= value <= MAX_SAFE


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj)
        obj[key] = value
    return obj


def decode(raw):
    return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=unique,
                      parse_constant=lambda _: require(False))


def encode(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":")).encode("utf-8")


def exact(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys))
    return {key: obj[key] for key in keys}


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", value) is not None


def checked_binding(obj):
    result = exact(obj, BINDING)
    require(all(identifier(result[k]) for k in BINDING[:3]))
    require(result["owner"] == AUDIENCE)
    require(isinstance(result["fingerprint"], str) and
            re.fullmatch(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}", result["fingerprint"]))
    return result


def checked_grant(obj, binding):
    result = exact(obj, GRANT)
    require(checked_binding({k: result[k] for k in BINDING}) == binding)
    require(result["audience"] == AUDIENCE and result["capability"] == CAPABILITY and result["effect"] == "read")
    require(type(result["revoked"]) is bool and integer(result["notBefore"]) and integer(result["expires"]))
    require(result["notBefore"] < result["expires"])
    return result


def fingerprint(der):
    return ":".join(f"{byte:02X}" for byte in hashlib.sha256(der).digest())


def context(directory, role):
    if role == "client":
        ctx = ssl.create_default_context(cafile=str(directory / "ca.pem"))
        name = "owner-client"
    else:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_verify_locations(cafile=str(directory / "ca.pem"))
        ctx.verify_mode = ssl.CERT_REQUIRED
        name = "server"
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(str(directory / (name + ".pem")), str(directory / (name + ".key")))
    return ctx


def deadline(_signum, _frame):
    raise TimeoutError("fixture deadline")


class Verifier:
    def __init__(self, directory, port):
        self.ctx = context(directory, "client")
        self.port = port
        self.issuer_pin = fingerprint(ssl.PEM_cert_to_DER_cert((directory / "issuer.pem").read_text()))
        pem = (directory / "signing-public.pem").read_bytes()
        require(len(pem) <= 256 and pem.startswith(b"-----BEGIN PUBLIC KEY-----\n"))
        der = base64.b64decode(b"".join(pem.splitlines()[1:-1]), validate=True)
        # RFC 8410 Ed25519 SPKI encoding: fixed algorithm identifier, 32-byte key.
        require(len(der) == 44 and der[:12] == bytes.fromhex("302a300506032b6570032100"))
        self.pem = pem
        self.sequence = 0
        self.epoch = 0

    def verify(self, envelope, nonce, started):
        require(len(envelope) <= 16384)
        obj = exact(decode(envelope), ("payload", "signature"))
        require(encode(obj) == envelope and isinstance(obj["payload"], str))
        payload = obj["payload"].encode("utf-8")
        sig = obj["signature"]
        require(len(payload) <= 8192 and isinstance(sig, str) and re.fullmatch("[0-9a-f]{128}", sig))
        # Use the existing OpenSSL executable for standard Ed25519 verification.
        # The directory is private and all inputs are bounded; no shell is invoked.
        with tempfile.TemporaryDirectory(prefix="nexus-verify-") as tmp:
            tmp = Path(tmp)
            (tmp / "key.pem").write_bytes(self.pem)
            (tmp / "message").write_bytes(DOMAIN + payload)
            (tmp / "signature").write_bytes(bytes.fromhex(sig))
            remaining = 0.75 - (time.monotonic() - started)
            require(remaining > 0)
            verified = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(tmp / "key.pem"),
                                       "-rawin", "-in", str(tmp / "message"), "-sigfile", str(tmp / "signature")],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      timeout=remaining, check=False)
            require(verified.returncode == 0)
        snapshot = exact(decode(payload), SNAPSHOT)
        require(type(snapshot["version"]) is int and snapshot["version"] == 1 and
                snapshot["authorityId"] == AUTHORITY and snapshot["audience"] == AUDIENCE and snapshot["nonce"] == nonce)
        seq, epoch, checked = (snapshot[k] for k in ("sequence", "epoch", "checkedAt"))
        require(integer(seq) and integer(epoch) and integer(checked) and seq >= self.sequence and
                self.epoch <= epoch <= seq and abs(checked - CLOCK) <= 1000)
        snapshot["enrollment"] = checked_binding(snapshot["enrollment"])
        if snapshot["grant"] is not None:
            snapshot["grant"] = checked_grant(snapshot["grant"], snapshot["enrollment"])
            require(snapshot["grant"]["notBefore"] <= min(CLOCK, checked))
        require(encode(snapshot) == payload and time.monotonic() - started <= 0.75)
        self.sequence, self.epoch = seq, epoch
        return snapshot, max(checked, CLOCK)

    def snapshot(self):
        started = time.monotonic()
        nonce = secrets.token_hex(32)
        body = encode({"audience": AUDIENCE, "nonce": nonce})
        connection = http.client.HTTPSConnection("127.0.0.1", self.port, context=self.ctx, timeout=0.75)
        signal.setitimer(signal.ITIMER_REAL, 0.75)
        try:
            connection.connect()
            require(fingerprint(connection.sock.getpeercert(binary_form=True)) == self.issuer_pin)
            connection.request("POST", "/nexus/issuer/1/snapshot", body=body,
                               headers={"Content-Type": "application/json", "Connection": "close"})
            response = connection.getresponse()
            require(response.status == 200 and response.getheader("Content-Type") == "application/json" and
                    response.getheader("Cache-Control") == "no-store" and response.getheader("Transfer-Encoding") is None)
            lengths = response.headers.get_all("Content-Length") or []
            require(len(lengths) == 1 and re.fullmatch(r"[0-9]{1,5}", lengths[0]) and 0 < int(lengths[0]) <= 16384)
            raw = response.read(16385)
            require(len(raw) == int(lengths[0]))
            return self.verify(raw, nonce, started)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            connection.close()


def parse_request(peer, port):
    raw = b""
    end = time.monotonic() + 1
    while b"\r\n\r\n" not in raw:
        remaining = end - time.monotonic()
        require(remaining > 0 and len(raw) < 4096)
        peer.settimeout(remaining)
        chunk = peer.recv(4096 - len(raw))
        require(chunk)
        raw += chunk
    header, extra = raw.split(b"\r\n\r\n", 1)
    require(not extra)
    lines = header.decode("ascii").split("\r\n")
    match = re.fullmatch(r"GET (\S+) HTTP/1\.1", lines[0])
    require(match and match[1] in (PREFIX, TARGET))
    headers = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        require(colon and re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name))
        name = name.lower()
        require(name not in headers and all(32 <= ord(c) <= 126 for c in value))
        headers[name] = value.strip()
    require(headers.get("host") == f"127.0.0.1:{port}" and
            not any(k in headers for k in ("authorization", "x-actor", "forwarded", "transfer-encoding", "content-length")) and
            not any(k.startswith("x-forwarded-") for k in headers))
    return match[1]


def reply(peer, status, obj):
    body = encode(obj)
    reason = {200: "OK", 404: "Not Found", 503: "Unavailable"}[status]
    peer.settimeout(1)
    peer.sendall(f"HTTP/1.1 {status} {reason}\r\nContent-Type: application/json\r\nCache-Control: no-store\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii") + body)


def handle(peer, port, verifier):
    try:
        path = parse_request(peer, port)
    except (ValueError, OSError):
        return reply(peer, 404, DENIED)
    try:
        snapshot, checked_at = verifier.snapshot()
    except (ValueError, OSError, http.client.HTTPException, subprocess.SubprocessError):
        return reply(peer, 503, UNAVAILABLE)
    grant = snapshot["grant"]
    allowed = (grant is not None and not grant["revoked"] and
               fingerprint(peer.getpeercert(binary_form=True)) == snapshot["enrollment"]["fingerprint"] and
               grant["notBefore"] <= checked_at < grant["expires"])
    if path == PREFIX:
        return reply(peer, 200, {"ok": True, "version": "0.3", "capabilities": [DESCRIPTOR] if allowed else []})
    if not allowed:
        return reply(peer, 404, DENIED)
    reply(peer, 200, {"ok": True, "version": "0.3", "data": {"status": "synthetic-ready"}})


def main(directory, parent):
    signal.signal(signal.SIGALRM, deadline)
    port = json.loads((directory / "config.json").read_text())["issuerPort"]
    require(integer(port) and 1 <= port <= 65535)
    verifier = Verifier(directory, port)
    ctx = context(directory, "server")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        actual = listener.getsockname()[1]
        print(json.dumps({"type": "ready", "role": "python-owner", "port": actual}), flush=True)
        listener.settimeout(0.5)
        while os.getppid() == parent:
            try:
                raw, _ = listener.accept()
            except TimeoutError:
                continue
            with raw:
                raw.settimeout(1)
                try:
                    with ctx.wrap_socket(raw, server_side=True) as peer:
                        handle(peer, actual, verifier)
                except (OSError, ValueError):
                    pass


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
