"""Disposable ntfy 2.38.3 authenticated publish/read ACL qualification."""
import base64
import os
import secrets
import subprocess
import time

IMAGE = "sha256:98297573e41b6013885bf9a87517c6b852be1f105ee4163ad312946d0513a21c"

def main():
    check = subprocess.run(["docker","image","inspect",IMAGE,"--format","{{.Id}}"],capture_output=True,text=True,check=True,timeout=10)
    assert check.stdout.strip() == IMAGE
    name = "gc-ntfy-fixture-" + secrets.token_hex(8)
    # No production config, secrets, mount, network, or port mapping.
    start = ["docker","run","--rm","-d","--pull","never","--name",name,
        "--network","none","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges",
        "--user","1001:1001","--memory","256m","--cpus","0.5","--pids-limit","64",
        "--tmpfs","/tmp:rw,nosuid,nodev,noexec,size=32m,uid=1001,gid=1001,mode=0700",
        "--entrypoint","/bin/sh",IMAGE,"-c","while :; do sleep 60; done"]
    env = {k:v for k,v in os.environ.items() if not k.startswith("NTFY_")}
    def execute(args, stdin=None, timeout=20):
        p = subprocess.run(["docker","exec","-i",name,*args],input=stdin,
            capture_output=True,text=True,timeout=timeout,env=env)
        if p.returncode:
            raise RuntimeError("isolated fixture command failed: " + args[0])
        return p.stdout
    def setup_user(user,password,grant):
        # Password crosses stdin only; env exists only for the disposable ntfy process.
        execute(["/bin/sh","-c",'IFS= read -r NTFY_PASSWORD; export NTFY_PASSWORD; export NTFY_CONFIG_FILE=/tmp/server.yml; export NTFY_AUTH_FILE=/tmp/auth.db; export NTFY_AUTH_DEFAULT_ACCESS=deny-all; exec ntfy user --config /tmp/server.yml --auth-file /tmp/auth.db add "$1"',"fixture",user],password+"\n")
        execute(["ntfy","access","--config","/tmp/server.yml","--auth-file","/tmp/auth.db",user,"gc-fixture",grant])
    def request(method,path,user=None,password=None,message=None):
        # Send synthetic HTTP over isolated loopback, with credentials only in stdin.
        body = b"" if message is None else message.encode()
        headers = [f"{method} {path} HTTP/1.1","Host: 127.0.0.1:8080","Connection: close"]
        if user is not None:
            headers.append("Authorization: Basic "+base64.b64encode((user+":"+password).encode()).decode())
        if method=="POST":
            headers.extend(["Content-Type: text/plain",f"Content-Length: {len(body)}"])
        raw = ("\r\n".join(headers)+"\r\n\r\n").encode()+body
        p = subprocess.run(["docker","exec","-i",name,"/bin/sh","-c","exec nc -w 5 127.0.0.1 8080"],input=raw,capture_output=True,timeout=12,env=env)
        if not p.stdout.startswith(b"HTTP/1."):raise RuntimeError("no fixture HTTP response")
        header,_,payload = p.stdout.partition(b"\r\n\r\n")
        return int(header.split(b" ")[1]),payload
    def expect(code,*args,**kwargs):
        status,body=request(*args,**kwargs)
        assert status in code, (args[0],status,code)
        return body
    try:
        subprocess.run(start,check=True,capture_output=True,timeout=20,env=env)
        execute(["/bin/sh","-c","umask 077; printf 'auth-file: /tmp/auth.db\nauth-default-access: deny-all\n' >/tmp/server.yml"])
        execute(["/bin/sh","-c","ntfy serve --config /tmp/server.yml --listen-http 127.0.0.1:8080 --auth-file /tmp/auth.db --auth-default-access deny-all --cache-file /tmp/cache.db >/tmp/server.log 2>&1 &"])
        for _ in range(30):
            try:
                expect({200},"GET","/v1/health")
                break
            except RuntimeError:time.sleep(.3)
        else:raise RuntimeError("fixture startup failed")
        passwords={u:secrets.token_urlsafe(24) for u in ("gcwriter","gcreader","gcother")}
        for u,grant in [("gcwriter","wo"),("gcreader","ro"),("gcother","deny")]:
            setup_user(u,passwords[u],grant)
        poll="/gc-fixture/json?poll=1&since=all"
        expect({401,403},"POST","/gc-fixture",message="denied")
        expect({401,403},"GET",poll)
        expect({401,403},"POST","/gc-fixture",user="gcreader",password=passwords["gcreader"],message="denied")
        expect({401,403},"GET",poll,user="gcwriter",password=passwords["gcwriter"])
        expect({401,403},"GET",poll,user="gcother",password=passwords["gcother"])
        expect({401,403},"POST","/gc-other",user="gcwriter",password=passwords["gcwriter"],message="denied")
        msg="GoreeCloud synthetic notification"
        body=expect({200},"POST","/gc-fixture",user="gcwriter",password=passwords["gcwriter"],message=msg)
        assert b'"event":"message"' in body and msg.encode() in body
        body=expect({200},"GET",poll,user="gcreader",password=passwords["gcreader"])
        assert msg.encode() in body and b'"topic":"gc-fixture"' in body
        assert b'"message":"denied"' not in body
        print("PASS publish and authenticated cached subscription readback; anonymous, role, cross-topic and unrelated-user denial",flush=True)
    finally:
        if subprocess.run(["docker","container","inspect",name],capture_output=True,timeout=10).returncode==0:
            subprocess.run(["docker","rm","-f",name],check=True,capture_output=True,timeout=20)
        assert subprocess.run(["docker","container","inspect",name],capture_output=True,timeout=10).returncode!=0
    print("PASS isolated container cleanup",flush=True)
if __name__=="__main__":main()
