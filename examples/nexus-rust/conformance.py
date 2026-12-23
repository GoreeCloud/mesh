# SPDX-License-Identifier: Apache-2.0
"""Independent black-box test of the Rust fixture, using only the Python stdlib."""
import http.client
import json
import pathlib
import secrets
import select
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "synthetic"))
from importlib.util import spec_from_file_location, module_from_spec
spec = spec_from_file_location("legacy", ROOT.parent / "synthetic" / "capability-http-client.py")
legacy = module_from_spec(spec)
spec.loader.exec_module(legacy)

class Conformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.alpha, cls.beta = secrets.token_hex(32), secrets.token_hex(32)
        binary = ROOT / "target" / "debug" / "nexus-read-fixture"
        cls.proc = subprocess.Popen([str(binary)], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        cls.addClassCleanup(cls.cleanup)
        cls.proc.stdin.write(json.dumps({"alpha_token": cls.alpha, "beta_token": cls.beta}))
        cls.proc.stdin.close()
        if not select.select([cls.proc.stdout], [], [], 5)[0]:
            raise RuntimeError("fixture startup deadline")
        cls.origin = cls.proc.stdout.readline().strip()
        assert cls.origin.startswith("http://127.0.0.1:")
        cls.port = int(cls.origin.rsplit(":", 1)[1])
    @classmethod
    def cleanup(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.wait(timeout=3)
        cls.proc.stdout.close()
        cls.proc.stderr.close()
    def call(self, path, token=None, method="GET", headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            req_headers = dict(headers or {})
            if token is not None:
                req_headers["Authorization"] = "Bearer " + token
            conn.request(method, path, body=body, headers=req_headers)
            res = conn.getresponse()
            content = res.read(8193)
            self.assertLessEqual(len(content), 8192)
            return res.status, dict(res.getheaders()), content
        finally:
            conn.close()
    def test_legacy_client_both_scopes(self):
        legacy.run(self.origin, self.alpha)
        legacy.run(self.origin, self.beta)
    def test_portable_descriptors_and_data(self):
        prefix = "/nexus/0.2/capabilities"
        for token, scope in [(self.alpha, "alpha"), (self.beta, "beta")]:
            status, headers, data = self.call(prefix, token)
            self.assertEqual(status, 200)
            self.assertEqual(headers["cache-control"], "no-store")
            catalog = json.loads(data)
            self.assertEqual(catalog["version"], "0.2")
            self.assertEqual(len(catalog["capabilities"]), 1)
            cap = catalog["capabilities"][0]
            self.assertEqual(cap["id"], "fixture." + scope + ".status.read")
            self.assertEqual(cap["effect"], "read-only")
            for side in ("input", "output"):
                self.assertEqual(cap[side+"_schema"], json.loads((ROOT/"contracts"/("read-"+side+".schema.json")).read_text()))
            status, _, data = self.call(prefix+"/"+cap["id"], token)
            self.assertEqual(status, 200)
            value = json.loads(data)["data"]
            self.assertEqual(set(value), {"environment", "evidence_status", "state", "observed_at"})
            self.assertEqual(value["environment"], "synthetic-local-only")
            self.assertEqual(value["evidence_status"], "prototype")
            self.assertEqual(value["state"], "ok")
            self.assertEqual(self.call(prefix, token, "HEAD")[2], b"")
    def test_denials(self):
        p="/nexus/0.2/capabilities"
        self.assertEqual(self.call(p)[0],401)
        self.assertEqual(self.call(p,"0"*64)[0],401)
        denied=self.call(p+"/fixture.beta.status.read",self.alpha)
        unknown=self.call(p+"/fixture.unknown.status.read",self.alpha)
        self.assertEqual(denied[0],404)
        self.assertEqual(denied[2],unknown[2])
        for path in [p+"?a=1",p+"/fixture..status.read",p+"/fixture.alpha.status.%72ead","/nexus/0.3/capabilities"]:
            self.assertEqual(self.call(path,self.alpha)[0],404)
        self.assertEqual(self.call(p,self.alpha,"POST")[0],405)
        self.assertEqual(self.call(p,self.alpha,"POST",body="{}")[0],400)
        for headers in [{"Host":"example.invalid"},{"Origin":"https://example.invalid"},{"X-Forwarded-For":"127.0.0.1"}]:
            self.assertEqual(self.call(p,self.alpha,headers=headers)[0],400)
    def test_duplicate_authorization(self):
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=4)
        try:
            conn.putrequest("GET","/nexus/0.2/capabilities")
            conn.putheader("Authorization","Bearer "+self.alpha)
            conn.putheader("Authorization","Bearer "+self.beta)
            conn.endheaders()
            res=conn.getresponse()
            self.assertEqual(res.status,401)
            res.read()
        finally:
            conn.close()

if __name__ == "__main__":
    unittest.main(verbosity=2)
