#!/usr/bin/python3
"""Offline Wrangler Pages protocol qualification. Never accepts real credentials."""
import base64
from collections import Counter
import email
from email import policy
import hashlib
import http.server
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import threading
import time

PROJECT="goreecloud-website"
COMMIT="29d757be80d2325e95a84850ac82c3e0d2ffcf8f"
BRANCH="gc-preview-"+COMMIT[:12]
ACCOUNT="a"*32
ID="11111111-1111-4111-8111-111111111111"
NAMES={"index.html","404.html","_headers","robots.txt","sitemap.xml","assets/logo.svg","assets/favicon.svg","assets/connected-world.svg","assets/site.css","assets/theme.js"}
HASH=re.compile(r"[a-f0-9]{32}")
ROOT="/client/v4/accounts/"+ACCOUNT+"/pages/projects/"+PROJECT

class Denied(Exception):pass
def require(v):
    if not v:raise Denied()
def decode(b):
    def unique(pairs):
        d={}
        for k,v in pairs:
            require(k not in d);d[k]=v
        return d
    return json.loads(b,object_pairs_hook=unique)

def fields(content_type,body):
    require(content_type.startswith("multipart/form-data;"))
    msg=email.message_from_bytes(("Content-Type: "+content_type+"\r\nMIME-Version: 1.0\r\n\r\n").encode("ascii")+body,policy=policy.default)
    require(msg.is_multipart() and not msg.defects)
    out={}
    for item in msg.iter_parts():
        name=item.get_param("name",header="content-disposition")
        require(name and name not in out and not item.is_multipart() and not item.defects)
        out[name]=item.get_payload(decode=True)
    return out

class Gate:
    def __init__(self,data,token,jwt):
        require(set(data)==NAMES)
        self.data=data;self.token=token;self.jwt=jwt
        self.keys=set();self.counts=Counter();self.uploaded={};self.upload_counts=Counter();self.upsert=False;self.created=False
        self.denied=0;self.routes={};self.lock=threading.Lock();self.final_request=None
    def request(self,method,path,auth,ctype,body):
        with self.lock:
            try:
                return self.accept(method,path,auth,ctype,body)
            except (Denied,ValueError,TypeError,KeyError,UnicodeError):
                self.denied+=1;raise Denied() from None
    def accept(self,method,path,auth,ctype,body):
        require(auth=="Bearer "+(self.jwt if path.startswith("/client/v4/pages/assets/") else self.token))
        key=method+" "+path
        self.routes[key]=self.routes.get(key,0)+1
        require(sum(self.routes.values())<=40)
        if method=="GET" and path==ROOT:
            require(not body)
            return {"name":PROJECT,"production_branch":"main","subdomain":PROJECT+".pages.dev","deployment_configs":{"preview":{"compatibility_date":"2026-01-01","compatibility_flags":[]},"production":{"compatibility_date":"2026-01-01","compatibility_flags":[]}}}
        if method=="GET" and path==ROOT+"/upload-token":
            require(not body and not self.created);return {"jwt":self.jwt}
        if method=="POST" and path=="/client/v4/pages/assets/check-missing":
            x=decode(body);require(set(x)=={"hashes"} and isinstance(x["hashes"],list))
            ks=x["hashes"];require(len(ks)==len(NAMES)-1 and len(set(ks))==len(set(v for n,v in self.data.items() if n!="_headers")) and all(isinstance(k,str) and HASH.fullmatch(k) for k in ks))
            require(not self.keys and not self.created);self.keys=set(ks);self.counts=Counter(ks);return ks
        if method=="POST" and path=="/client/v4/pages/assets/upload":
            x=decode(body);require(isinstance(x,list) and 0<len(x)<=9 and not self.created and not self.upsert)
            staged={};counts=Counter()
            for item in x:
                require(set(item)=={"key","value","metadata","base64"} and item["base64"] is True and item["key"] in self.keys)
                b=base64.b64decode(item["value"],validate=True)
                require(b in [v for n,v in self.data.items() if n!="_headers"] and set(item["metadata"])=={"contentType"})
                k=item["key"];counts[k]+=1
                require(self.upload_counts[k]+counts[k]<=self.counts[k] and (k not in self.uploaded or self.uploaded[k]==b) and (k not in staged or staged[k]==b))
                staged[k]=b
            self.uploaded.update(staged);self.upload_counts.update(counts);return {}
        if method=="POST" and path=="/client/v4/pages/assets/upsert-hashes":
            x=decode(body);require(set(x)=={"hashes"} and isinstance(x["hashes"],list) and Counter(x["hashes"])==self.counts and self.upload_counts==self.counts and set(self.uploaded)==self.keys and not self.created and not self.upsert)
            self.upsert=True;return {}
        if method=="POST" and path==ROOT+"/deployments":
            require(self.upsert and not self.created)
            f=fields(ctype,body)
            require(set(f)=={"manifest","branch","commit_hash","commit_dirty","_headers"})
            require(f["branch"]==BRANCH.encode() and f["commit_hash"]==COMMIT.encode() and f["commit_dirty"]==b"false" and f["_headers"]==self.data["_headers"])
            m=decode(f["manifest"]);require(set(m)=={"/"+n for n in NAMES if n!="_headers"} and set(m.values())==self.keys)
            require(Counter(m.values())==self.counts and all(self.uploaded[m["/"+n]]==v for n,v in self.data.items() if n!="_headers"))
            self.final_request=(ctype,body);self.created=True;return self.result()
        if method=="GET" and path==ROOT+"/deployments/"+ID:
            require(self.created and not body);return self.result()
        raise Denied()
    def result(self):
        return {"id":ID,"project_name":PROJECT,"environment":"preview","url":"https://fixture."+PROJECT+".pages.dev","latest_stage":{"name":"deploy","status":"success"},"aliases":[]}

def run():
    # Refuse even a default route; the caller must establish an isolated netns.
    routes=Path("/proc/net/route").read_text().splitlines()[1:]
    require(not any(line.split()[1]=="00000000" for line in routes if line.split()))
    require({name for _,name in socket.if_nameindex()}=={"lo"})
    require(os.environ.get("HOME")=="/home/test" and not any(k.startswith(("CLOUDFLARE_","CF_")) for k in os.environ))
    public=Path("/reviewed-public")
    require({str(p.relative_to(public)) for p in public.rglob("*") if p.is_file()}==NAMES)
    data={n:(public/n).read_bytes() for n in NAMES}
    require(sum(map(len,data.values()))==47990)
    token="fixture-only-"+secrets.token_hex(24)
    jwt="e30."+base64.urlsafe_b64encode(json.dumps({"exp":int(time.time())+300,"max_file_count_allowed":20}).encode()).decode().rstrip("=")+".fictional"
    gate=Gate(data,token,jwt)
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_GET(self):self.handle_request()
        def do_POST(self):self.handle_request()
        def do_DELETE(self):self.handle_request()
        def handle_request(self):
            try:
                require(self.headers.get("Transfer-Encoding") is None)
                n=int(self.headers.get("Content-Length","0"))
                require(0<=n<=1024*1024)
                body=self.rfile.read(n)
                result=gate.request(self.command,self.path,self.headers.get("Authorization"),self.headers.get("Content-Type",""),body)
                payload={"success":True,"errors":[],"messages":[],"result":result}
                code=200
            except (Denied,ValueError):
                payload={"success":False,"errors":[{"code":400,"message":"fixture request denied"}],"messages":[]};code=400
            b=json.dumps(payload).encode()
            self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    with http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        server.daemon_threads=True
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        env={"HOME":"/home/test","PATH":"/usr/bin:/bin","CI":"true","WRANGLER_SEND_METRICS":"false","WRANGLER_LOG_SANITIZE":"true","NODE_OPTIONS":"--max-old-space-size=192","CLOUDFLARE_ACCOUNT_ID":ACCOUNT,"CLOUDFLARE_API_TOKEN":token,"CLOUDFLARE_API_BASE_URL":"http://127.0.0.1:"+str(server.server_port)+"/client/v4"}
        try:
            r=subprocess.run(["/node","/tool/node_modules/wrangler/bin/wrangler.js","pages","deploy","/reviewed-public","--project-name",PROJECT,"--branch",BRANCH,"--commit-hash",COMMIT,"--commit-dirty=false","--no-bundle","--install-skills=false"],env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=35)
        finally:
            server.shutdown();worker.join(timeout=3)
    # Do not emit child logs or fictional tokens. Route names are fixed or
    # projected to a generic unexpected-path label.
    print(json.dumps({"exit":r.returncode,"created":gate.created,"denied":gate.denied,"uploaded":len(gate.uploaded),"routes":{k.replace(ROOT,"PROJECT").replace("/client/v4/pages/assets/","ASSET/").replace(ID,"FIXTURE_ID"):v for k,v in gate.routes.items() if k.startswith(("GET "+ROOT,"POST "+ROOT,"POST /client/v4/pages/assets/"))}},sort_keys=True),flush=True)
    require(r.returncode==0 and gate.created and gate.denied==0 and len(gate.uploaded)==8 and sum(gate.upload_counts.values())==9)
    # Negative final-create checks run against the same request validator,
    # independently of successful state. No second remote call or upload.
    bad=Gate(data,token,jwt)
    for method,path,auth in [("DELETE",ROOT,"Bearer "+token),("POST",ROOT+"/deployments","Bearer "+token),("GET",ROOT,"Bearer wrong"),("POST",ROOT.replace(PROJECT,"other")+"/deployments","Bearer "+token)]:
        try:bad.request(method,path,auth,"",b"")
        except Denied:continue
        raise AssertionError("unexpected request accepted")
    require(bad.denied==4 and not bad.created)
    # Reuse the actual accepted multipart envelope for mutation tests.
    # Each new validator starts with the exact prior asset state, never a live API.
    ctype,body=gate.final_request
    for label,modified in [
        ("production-branch",body.replace(BRANCH.encode(),b"main")),
        ("changed-commit",body.replace(COMMIT.encode(),b"b"*40)),
        ("dirty-commit",body.replace(b"\r\nfalse\r\n",b"\r\ntrue\r\n")),
        ("changed-headers",body.replace(data["_headers"],b"unreviewed headers")),
        ("changed-path",body.replace(b"/index.html",b"/extra.html")),
    ]:
        require(modified!=body)
        g=Gate(data,token,jwt)
        g.keys=gate.keys.copy();g.counts=gate.counts.copy();g.uploaded=gate.uploaded.copy()
        g.upload_counts=gate.upload_counts.copy();g.upsert=True
        try:g.request("POST",ROOT+"/deployments","Bearer "+token,ctype,modified)
        except Denied:require(not g.created);continue
        raise AssertionError("mutation accepted: "+label)
    try:gate.request("POST",ROOT+"/deployments","Bearer "+token,ctype,body)
    except Denied:pass
    else:raise AssertionError("second create accepted")
    print("NEGATIVE_REQUEST_CHECKS_PASS 10",flush=True)
    print("WRANGLER_FICTIONAL_PROTOCOL_PASS",flush=True)
if __name__=="__main__":
    run()
