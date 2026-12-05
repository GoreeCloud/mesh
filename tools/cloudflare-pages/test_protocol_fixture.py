import base64
import json
import unittest
from collections import Counter
from protocol_fixture import Gate, Denied, NAMES, ROOT, BRANCH, COMMIT, ID

def encode(x):
    return json.dumps(x).encode()

def multipart(parts):
    boundary="gc-fictional-boundary"
    body=b""
    for name,value in parts.items():
        body+=("--"+boundary+"\r\nContent-Disposition: form-data; name=\""+name+"\"\r\n\r\n").encode()+value+b"\r\n"
    return "multipart/form-data; boundary="+boundary,body+("--"+boundary+"--\r\n").encode()

class TestGate(unittest.TestCase):
    def setUp(self):
        self.data={n:n.encode() for n in NAMES}
        self.data["assets/favicon.svg"]=self.data["assets/logo.svg"]
        values=sorted(set(v for n,v in self.data.items() if n!="_headers"))
        keys={v:format(i+1,"032x") for i,v in enumerate(values)}
        self.manifest={"/"+n:keys[v] for n,v in self.data.items() if n!="_headers"}
        self.g=Gate(self.data,"fixture-account-token","fixture-upload-token")
        self.token="Bearer fixture-account-token"
        self.jwt="Bearer fixture-upload-token"
        self.items=[{"key":self.manifest["/"+n],"value":base64.b64encode(v).decode(),"base64":True,"metadata":{"contentType":"application/octet-stream"}} for n,v in self.data.items() if n!="_headers"]
        self.parts={"manifest":encode(self.manifest),"branch":BRANCH.encode(),"commit_hash":COMMIT.encode(),"commit_dirty":b"false","_headers":self.data["_headers"]}
    def request(self,method,path,auth,body=b"",ctype="application/json"):
        return self.g.request(method,path,auth,ctype,body)
    def prepare(self):
        k=list(self.manifest.values())
        self.assertEqual(self.request("POST","/client/v4/pages/assets/check-missing",self.jwt,encode({"hashes":k})),k)
        self.request("POST","/client/v4/pages/assets/upload",self.jwt,encode(self.items))
        self.request("POST","/client/v4/pages/assets/upsert-hashes",self.jwt,encode({"hashes":k}))
    def create(self,parts=None):
        c,b=multipart(self.parts if parts is None else parts)
        return self.request("POST",ROOT+"/deployments",self.token,b,c)
    def test_complete_exact_transaction(self):
        self.prepare();self.assertEqual(self.create()["id"],ID)
        self.assertTrue(self.g.created);self.assertEqual(len(self.g.uploaded),8)
        self.assertEqual(self.g.upload_counts,Counter(self.manifest.values()))
        self.assertEqual(self.request("GET",ROOT+"/deployments/"+ID,self.token)["environment"],"preview")
        with self.assertRaises(Denied):self.create()
    def test_wrong_credential_and_route(self):
        for method,path,auth in [("GET",ROOT,self.jwt),("DELETE",ROOT,self.token),("GET",ROOT+"?extra=1",self.token),("GET",ROOT.replace("goreecloud-website","other"),self.token)]:
            with self.assertRaises(Denied):self.request(method,path,auth)
        self.assertFalse(self.g.created)
    def test_create_requires_complete_upload(self):
        with self.assertRaises(Denied):self.create()
    def test_mutated_final_fields(self):
        self.prepare()
        for field,value in [("branch",b"main"),("commit_hash",b"b"*40),("commit_dirty",b"true"),("_headers",b"changed"),("manifest",b"{}"),("extra",b"ignored")]:
            parts=dict(self.parts);parts[field]=value
            with self.assertRaises(Denied):self.create(parts)
            self.assertFalse(self.g.created)
        self.assertEqual(self.create()["environment"],"preview")
    def test_changed_bytes(self):
        self.request("POST","/client/v4/pages/assets/check-missing",self.jwt,encode({"hashes":list(self.manifest.values())}))
        items=[dict(x) for x in self.items];items[0]["value"]=base64.b64encode(b"unreviewed").decode()
        with self.assertRaises(Denied):self.request("POST","/client/v4/pages/assets/upload",self.jwt,encode(items))
        self.assertEqual(self.g.uploaded,{})
    def test_duplicate_count_refused(self):
        self.request("POST","/client/v4/pages/assets/check-missing",self.jwt,encode({"hashes":list(self.manifest.values())}))
        items=self.items+[self.items[0]]
        with self.assertRaises(Denied):self.request("POST","/client/v4/pages/assets/upload",self.jwt,encode(items))
        self.assertEqual(self.g.uploaded,{})
    def test_duplicate_json_key_refused(self):
        with self.assertRaises(Denied):self.request("POST","/client/v4/pages/assets/check-missing",self.jwt,b'{"hashes":[],"hashes":[]}')
if __name__=="__main__":unittest.main()
