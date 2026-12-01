#!/usr/bin/env python3
"""Owner-local bounded stdio MCP prototype, no network listener or credential export."""
import argparse, hashlib, json, os, re, stat, subprocess, sys, tempfile
from pathlib import Path

MAX_FRAME=131072
MAX_TEXT=32768
MAX_PAGED=1024*1024
PAGE_CHARS=4096
VERSIONS={"2025-06-18","2025-03-26"}
def relative(p):
    if type(p) is not str or not p or len(p)>512 or any(ord(c)<32 or ord(c)==127 for c in p) or any(c in p for c in "\\%?#"):
        raise ValueError("invalid path")
    if any(not x or x in (".","..") or x.strip()!=x for x in p.split("/")):
        raise ValueError("invalid path")
    return p
def private_dir(p):
    p.mkdir(mode=0o700,exist_ok=True)
    st=p.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700 or p.resolve()!=p:
        raise ValueError("unsafe workspace")
    return p
def schema(fields):
    return {"type":"object","properties":{k:{"type":"string"} for k in fields},"required":list(fields),"additionalProperties":False}
FIELDS={"opencloud_list_directory":("directory",),"opencloud_allowed_paths":(),"opencloud_stat":("path",),"opencloud_read_page":("path","offset","etag","file_id"),"opencloud_patch_text":("path","start","end","text","etag","file_id"),"opencloud_read":("path",),"opencloud_create":("path","text"),"opencloud_edit":("path","text","etag","file_id"),"opencloud_delete":("path","etag","file_id")}
DESCRIPTIONS={"opencloud_list_directory":"List direct children of one explicitly permitted directory; does not grant file access.","opencloud_allowed_paths":"List exact launch-authorized paths, not a live directory listing.","opencloud_stat":"Return metadata and text character count for a permitted UTF-8 file up to 1 MiB.","opencloud_read_page":"Read up to 4096 Unicode characters at a revision-pinned character offset.","opencloud_patch_text":"Replace a reviewed Unicode character range with text, preserving other content; requires write permission and revision.","opencloud_read":"Read one explicitly permitted UTF-8 file; returns revision for reviewed edits.","opencloud_create":"Create an absent file after preflight, then verify exact bytes; server create is non-atomic.","opencloud_edit":"Replace an existing permitted file with reviewed revision and private backup.","opencloud_delete":"Delete one permitted file with reviewed revision and backup; server deletion is not atomic."}
class Bridge:
    def __init__(self, allowed, write, create, delete, directories=()):
        self.allowed=frozenset(relative(x) for x in allowed)
        self.directories=frozenset("." if x=="." else relative(x) for x in directories)
        self.names={"opencloud_allowed_paths"}
        if self.allowed: self.names.update(("opencloud_read","opencloud_stat","opencloud_read_page"))
        if self.directories: self.names.add("opencloud_list_directory")
        if write: self.names.update(("opencloud_edit","opencloud_patch_text"))
        if create: self.names.add("opencloud_create")
        if delete: self.names.add("opencloud_delete")
        self.home=Path.home()
        self.cli=self.home/".local/bin/gc-services"
        st=self.cli.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o022 or self.cli.resolve()!=self.cli:
            raise ValueError("unsafe CLI")
        self.base=private_dir(self.home/".local/share/goreecloud/service-cli/opencloud-mcp-recovery")
        self.ready=False
        self.started=False
    def run(self,*args):
        proc=subprocess.run([str(self.cli),*args],capture_output=True,timeout=150,stdin=subprocess.DEVNULL,env={"HOME":str(self.home),"PATH":"/usr/local/bin:/usr/bin:/bin","LANG":"C.UTF-8"})
        if proc.returncode or len(proc.stdout)>65536:
            raise ValueError("CLI operation refused or uncertain; inspect privately before retry")
        return proc.stdout
    def operation(self,name,a):
        if name not in self.names or type(a) is not dict or set(a)!=set(FIELDS[name]) or any(type(v) is not str for v in a.values()):
            raise ValueError("operation or arguments denied")
        if name=="opencloud_allowed_paths":
            return {"paths":sorted(self.allowed),"live_listing":False,**({"directories":sorted(self.directories)} if self.directories else {})}
        listing=name=="opencloud_list_directory"
        if listing:
            p="." if a["directory"]=="." else relative(a["directory"])
            if p not in self.directories: raise ValueError("directory not permitted")
        else:
            p=relative(a["path"])
            if p not in self.allowed: raise ValueError("path not permitted")
        if "text" in a and not (0 if name=="opencloud_patch_text" else 1)<=len(a["text"].encode("utf-8"))<=MAX_TEXT:
            raise ValueError("text length rejected")
        if "etag" in a and not re.fullmatch(r'"[A-Za-z0-9._:-]{1,160}"',a["etag"]):
            raise ValueError("revision required")
        with tempfile.TemporaryDirectory(prefix="request-",dir=self.base) as temp:
            w=Path(temp)
            self.run("api","opencloud","GET","/graph/v1.0/me/drives","--output",str(w/"drives.json"))
            spaces=[x["id"] for x in json.loads((w/"drives.json").read_bytes())["value"] if x.get("driveType")=="personal"]
            if len(spaces)!=1 or not re.fullmatch(r"[A-Za-z0-9_!@$.:~-]+",spaces[0]) or ".." in spaces[0]:
                raise ValueError("personal space unavailable")
            path="/dav/spaces/"+spaces[0]+"/GoreeCloud"
            if p!=".": path+="/"+p
            def transfer(action,*args):
                return self.run("transfer","opencloud",action,"--path",path,*args)
            if listing:
                self.run("transfer","opencloud","list","--path",path,"--output",str(w/"listing"))
                b=(w/"listing").read_bytes()
                if len(b)>32768: raise ValueError("listing output exceeds MCP bound")
                data=json.loads(b)
                rows=data["entries"]
                if data["depth"]!=1 or type(rows) is not list or len(rows)>256 or data["count"]!=len(rows):
                    raise ValueError("invalid listing")
                for row in rows:
                    if type(row) is not dict or set(row)!={"name","type"} or row["type"] not in ("file","folder") or "/" in relative(row["name"]):
                        raise ValueError("invalid child entry")
                if len({r["name"] for r in rows})!=len(rows): raise ValueError("duplicate entry")
                return data
            def snapshot(limit=MAX_TEXT):
                meta=json.loads(transfer("snapshot","--output",str(w/"snapshot")))
                b=(w/"snapshot").read_bytes()
                if len(b)>limit or len(b)!=meta["size"] or hashlib.sha256(b).hexdigest()!=meta["sha256"]:
                    raise ValueError("file too large or integrity failed")
                return meta,b
            def index(k):
                v=a[k]
                if not re.fullmatch(r"0|[1-9][0-9]{0,6}",v):
                    raise ValueError("invalid character offset")
                return int(v)
            if name in ("opencloud_stat","opencloud_read_page"):
                meta,b=snapshot(MAX_PAGED)
                t=b.decode("utf-8")
                if name=="opencloud_stat":
                    return {**meta,"characters":len(t),"offset_unit":"Unicode code points"}
                if meta["etag"]!=a["etag"] or meta["file_id"]!=a["file_id"]:
                    raise ValueError("reviewed revision changed")
                start=index("offset")
                if start>len(t): raise ValueError("offset outside file")
                end=min(start+PAGE_CHARS,len(t))
                return {**meta,"text":t[start:end],"offset":start,"next_offset":end if end<len(t) else None,"characters":len(t)}
            if name=="opencloud_read":
                meta,b=snapshot()
                return {"text":b.decode("utf-8"),**meta}
            if name=="opencloud_create":
                content=a["text"].encode()
                (w/"input").write_bytes(content)
                transfer("upload","--input",str(w/"input"),"--confirm-write","--accept-nonatomic-create")
                meta,b=snapshot()
                if b!=content: raise ValueError("create readback mismatch")
                return {"status":"verified_created","atomic":False,**meta}
            meta,b=snapshot(MAX_PAGED if name in ("opencloud_patch_text","opencloud_delete") else MAX_TEXT)
            if meta["etag"]!=a["etag"] or meta["file_id"]!=a["file_id"]:
                raise ValueError("reviewed revision changed")
            recovery=Path(tempfile.mkdtemp(prefix="retained-",dir=self.base))
            revision=("--backup",str(recovery/"original"),"--expected-etag",a["etag"],"--expected-id",a["file_id"],"--confirm-write")
            if name in ("opencloud_edit","opencloud_patch_text"):
                if name=="opencloud_patch_text":
                    t=b.decode("utf-8"); start=index("start"); end=index("end")
                    if not 0<=start<=end<=len(t): raise ValueError("range outside file")
                    content=(t[:start]+a["text"]+t[end:]).encode("utf-8")
                    if not 0<len(content)<=MAX_PAGED: raise ValueError("result size rejected")
                else:
                    content=a["text"].encode()
                if content==b: return {"status":"unchanged",**meta}
                (w/"input").write_bytes(content)
                result=json.loads(transfer("replace","--input",str(w/"input"),*revision))
            else:
                result=json.loads(transfer("delete",*revision,"--confirm-delete","--accept-nonatomic-delete"))
            if (recovery/"original").read_bytes()!=b:
                raise ValueError("recovery copy mismatch; inspect current state")
            return {**result,"recovery_id":recovery.name}
    def handle(self,q):
        if type(q) is not dict or q.get("jsonrpc")!="2.0" or type(q.get("method")) is not str:
            return {"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid request"}}
        i=q.get("id")
        if "id" in q and (type(i) not in (str,int) or isinstance(i,str) and len(i)>128):
            return {"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid request ID"}}
        def result(v): return {"jsonrpc":"2.0","id":i,"result":v}
        def error(code,msg): return {"jsonrpc":"2.0","id":i,"error":{"code":code,"message":msg}}
        m=q["method"]; p=q.get("params",{})
        if type(p) is not dict: return error(-32602,"Invalid params") if "id" in q else None
        if "id" not in q:
            if m=="notifications/initialized" and self.started: self.ready=True
            return None
        if m=="initialize" and not self.started:
            version=p.get("protocolVersion")
            if type(version) is not str: return error(-32602,"Protocol version required")
            self.started=True
            return result({"protocolVersion":version if version in VERSIONS else "2025-06-18","capabilities":{"tools":{}},"serverInfo":{"name":"goreecloud-opencloud-owner-local","version":"0.3.0"}})
        if m=="ping": return result({})
        if not self.ready: return error(-32002,"Initialize first")
        if m=="tools/list" and not p:
            return result({"tools":[{"name":n,"description":DESCRIPTIONS[n],"inputSchema":schema(FIELDS[n])} for n in sorted(self.names)]})
        if m=="tools/call" and set(p)=={"name","arguments"} and type(p["name"]) is str:
            try:
                data=self.operation(p["name"],p["arguments"])
                return result({"content":[{"type":"text","text":json.dumps(data,ensure_ascii=False)}]})
            except (ValueError,OSError,subprocess.SubprocessError,KeyError,TypeError):
                return result({"isError":True,"content":[{"type":"text","text":"Operation denied, failed or uncertain. Verify state privately before retry."}]})
        return error(-32601,"Method not supported")
def serve(b):
    while True:
        line=sys.stdin.buffer.readline(MAX_FRAME+1)
        if not line: break
        try:
            if len(line)>MAX_FRAME or not line.endswith(b"\n"):
                print(json.dumps({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Frame too large or incomplete"}}),flush=True)
                break
            def unique(pairs):
                obj={}
                for k,v in pairs:
                    if k in obj: raise ValueError("duplicate key")
                    obj[k]=v
                return obj
            q=json.loads(line.decode("utf-8"),object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid constant")))
            reply=b.handle(q)
        except (ValueError,UnicodeError,RecursionError):
            reply={"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Invalid frame"}}
        if reply is not None: print(json.dumps(reply,ensure_ascii=False),flush=True)
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--allow-path",action="append",default=[])
    ap.add_argument("--allow-directory",action="append",default=[],help="Exact directory to list; . denotes project root")
    ap.add_argument("--allow-write",action="store_true")
    ap.add_argument("--allow-nonatomic-create",action="store_true")
    ap.add_argument("--allow-nonatomic-delete",action="store_true")
    a=ap.parse_args()
    if os.getuid()==0 or not (a.allow_path or a.allow_directory) or len(a.allow_path)>32 or len(a.allow_directory)>16 or (a.allow_nonatomic_delete or a.allow_nonatomic_create) and not a.allow_write or a.allow_write and not a.allow_path:
        ap.error("nonroot explicit owner scope required")
    os.umask(0o077)
    serve(Bridge(a.allow_path,a.allow_write,a.allow_nonatomic_create,a.allow_nonatomic_delete,a.allow_directory))
if __name__=="__main__":
    main()
