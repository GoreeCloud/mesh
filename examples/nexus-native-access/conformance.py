"""Independent stdlib client for the disposable Nexus 0.3 test profile."""
import http.client
import json
from pathlib import Path
import ssl
import sys

PREFIX = "/nexus/0.3/capabilities"
TARGET = PREFIX + "/fixture.alpha.status.read"
DESCRIPTOR = {"id": "fixture.alpha.status.read", "operation": "read", "effect": "read-only"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def request(port, directory, identity, path, headers=None, method="GET"):
    context = ssl.create_default_context(cafile=str(directory / "ca.pem"))
    context.verify_flags |= ssl.VERIFY_X509_STRICT
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    if identity:
        context.load_cert_chain(str(directory / (identity + ".pem")),
                                str(directory / (identity + ".key")))
    connection = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=3)
    try:
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        assert response.getheader("Cache-Control") == "no-store"
        assert response.getheader("Content-Type") == "application/json"
        raw = response.read(4097)
        assert len(raw) <= 4096
        return response.status, json.loads(raw, object_pairs_hook=unique_object)
    finally:
        connection.close()


def run(port, directory, mode):
    deny = (404, {"title": "Not found", "status": 404})
    def call(path=TARGET, identity="alice", **kwargs):
        return request(port, directory, identity, path, **kwargs)

    if mode == "allowed":
        assert call() == (200, {"ok": True, "version": "0.3", "data": {"status": "synthetic-ready"}})
        assert call(PREFIX) == (200, {"ok": True, "version": "0.3", "capabilities": [DESCRIPTOR]})
        assert call(identity="other") == deny
        assert call(PREFIX, "other") == (200, {"ok": True, "version": "0.3", "capabilities": []})
        assert call(path=TARGET + "?x=1") == deny
        assert call(path=TARGET.replace("0.3", "0.2")) == deny
        assert call(headers={"Authorization": "Bearer fixture-only"}) == deny
        assert call(headers={"Host": "other"}) == deny
        assert call(method="POST") == deny
        for identity in ("", "bad"):
            try:
                call(identity=identity)
            except (ssl.SSLError, ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected):
                pass
            else:
                raise AssertionError("unauthorized TLS peer received an HTTP response")
        assert call() == (200, {"ok": True, "version": "0.3", "data": {"status": "synthetic-ready"}})
    elif mode == "denied":
        assert call() == deny
        assert call(PREFIX) == (200, {"ok": True, "version": "0.3", "capabilities": []})
    elif mode == "unavailable":
        expected = (503, {"title": "Unavailable", "status": 503})
        assert call() == expected
        assert call(PREFIX) == expected
    else:
        raise ValueError("unknown conformance mode")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("conformance requires assertions")
    port = int(sys.argv[1])
    assert 1 <= port <= 65535
    run(port, Path(sys.argv[2]), sys.argv[3])
    print("Independent Python conformance passed:", sys.argv[3])
