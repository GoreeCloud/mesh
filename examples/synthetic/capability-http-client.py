# SPDX-License-Identifier: Apache-2.0
"""Independent Python standard-library conformance client; local fixture only."""
import http.client
import json
import re
import sys

def run(origin, token):
    m = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})", origin)
    if not m or not 1 <= int(m[1]) <= 65535:
        raise ValueError("Explicit loopback origin required")
    def get(path, method="GET"):
        conn = http.client.HTTPConnection("127.0.0.1", int(m[1]), timeout=5)
        try:
            conn.request(method, path, headers={"Authorization": "Bearer " + token})
            res = conn.getresponse()
            body = res.read(8193)
            assert len(body) <= 8192 and res.getheader("Cache-Control") == "no-store"
            return res.status, body, res.getheader("Content-Type")
        finally:
            conn.close()
    status, body, kind = get("/nexus/0.1/capabilities")
    assert status == 200 and kind == "application/json"
    catalog = json.loads(body)
    assert catalog["version"] == "0.1" and len(catalog["capabilities"]) == 1
    cap = catalog["capabilities"][0]["id"]
    assert re.fullmatch(r"[a-z][a-z0-9_]{1,100}", cap)
    status, body, _ = get("/nexus/0.1/capabilities/" + cap)
    assert status == 200 and json.loads(body)["data"]["environment"] == "synthetic-local-only"
    status, body, kind = get("/nexus/0.1/capabilities/unknown")
    assert status == 404 and kind == "application/problem+json" and json.loads(body)["status"] == 404
    assert get("/nexus/0.1/capabilities", "HEAD")[:2] == (200, b"")
    print("independent Python conformance passed")
if __name__ == "__main__":
    cfg = json.load(sys.stdin)  # test-only token via stdin, not argv or logs
    run(cfg["origin"], cfg["token"])
