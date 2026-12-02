#!/usr/bin/env python3
"""Disposable AdGuard server API lifecycle; no production volumes or networking."""
import base64, io, http.client, json, secrets, subprocess, time, sys
IMAGE='sha256:b20c8bade50b0e2bb3e57ed7bb1fd1c423d38bb56ec0bea74c3c0e09a05fb2bc'
def run(args,**kw): return subprocess.run(args,check=True,capture_output=True,timeout=20,**kw)
name='gc-adguard-isolated-'+secrets.token_hex(5)
cid=None
port=3000
password=secrets.token_urlsafe(32)+'aA9!'
auth='Basic '+base64.b64encode(('fixture:'+password).encode()).decode()
class Socket:
 def __init__(self,data): self.data=data
 def makefile(self,*a,**k): return io.BytesIO(self.data)
def request(method,path,data=None,authenticated=True):
 body=json.dumps(data,separators=(',',':')).encode() if data is not None else b''
 headers=[f'{method} {path} HTTP/1.1',f'Host: 127.0.0.1:{port}','Connection: close',f'Content-Length: {len(body)}','Content-Type: application/json']
 if authenticated: headers.append('Authorization: '+auth)
 raw=run(['docker','exec','-i',cid,'nc','-w','4','127.0.0.1',str(port)],input=('\r\n'.join(headers)+'\r\n\r\n').encode()+body).stdout
 r=http.client.HTTPResponse(Socket(raw));r.begin()
 b=r.read(1048577)
 if len(b)>1048576: raise RuntimeError('oversized response')
 return r.status,b
def check(method,path,data=None,authenticated=True):
 s,b=request(method,path,data,authenticated)
 if s!=200: raise RuntimeError(f'{method} {path} HTTP {s}')
 return b
def list_rules(): return json.loads(check('GET','/control/rewrite/list'))
def has(rows,rule): return any(all(x.get(k)==v for k,v in rule.items()) for x in rows)
def main():
 global cid,port
 try:
  cid=run(['docker','run','-d','--name',name,'--pull','never','--network','none','--read-only','--cap-drop','ALL','--cap-add','NET_BIND_SERVICE','--security-opt','no-new-privileges','--user','0:0','--memory','192m','--cpus','0.5','--pids-limit','64','--tmpfs','/opt/adguardhome/conf:rw,noexec,nosuid,nodev,uid=0,gid=0,mode=0700,size=16m','--tmpfs','/opt/adguardhome/work:rw,noexec,nosuid,nodev,uid=0,gid=0,mode=0700,size=32m',IMAGE]).stdout.decode().strip()
  cfg=json.loads(run(['docker','inspect',cid]).stdout)[0]
  print('Capability and mount checks',cfg['HostConfig']['CapDrop'],cfg['HostConfig']['CapAdd'],[(m['Type'],m['Destination']) for m in cfg['Mounts']],flush=True)
  assert cfg['HostConfig']['NetworkMode']=='none' and not cfg['HostConfig']['PortBindings'] and not cfg['HostConfig']['Binds'] and cfg['HostConfig']['ReadonlyRootfs'] and cfg['Config']['User']=='0:0' and cfg['HostConfig']['CapDrop']==['ALL'] and cfg['HostConfig']['CapAdd']==['CAP_NET_BIND_SERVICE'] and all(m['Type']=='tmpfs' for m in cfg['Mounts']) and set(cfg['HostConfig']['Tmpfs'])=={'/opt/adguardhome/conf','/opt/adguardhome/work'}
  print('Isolation verified: no network, published ports, host mounts; container root required for first setup; read-only rootfs and only NET_BIND_SERVICE',flush=True)
  for _ in range(15):
   try:
    if request('GET','/control/install/get_addresses',authenticated=False)[0]==200: break
   except (subprocess.SubprocessError,http.client.HTTPException): pass
   time.sleep(0.3)
  else: raise RuntimeError('setup not ready')
  check('POST','/control/install/configure',{'web':{'ip':'127.0.0.1','port':3001},'dns':{'ip':'127.0.0.1','port':5353},'username':'fixture','password':password,'language':'en'},False)
  port=3001
  for _ in range(15):
   try:
    if request('GET','/control/status')[0]==200: break
   except (subprocess.SubprocessError,http.client.HTTPException): pass
   time.sleep(0.3)
  else: raise RuntimeError('installed server not ready')
  assert request('GET','/control/rewrite/list',authenticated=False)[0] in (302,401,403)
  baseline=list_rules(); assert baseline==[]
  a={'domain':'gc-recovery.test','answer':'192.0.2.1'}; b={'domain':'gc-recovery.test','answer':'192.0.2.2'}
  check('POST','/control/rewrite/add',a); assert has(list_rules(),a); print('Authenticated add/readback passed',flush=True)
  check('PUT','/control/rewrite/update',{'target':a,'update':b}); assert has(list_rules(),b) and not has(list_rules(),a); print('Authenticated update/readback passed',flush=True)
  check('PUT','/control/rewrite/update',{'target':b,'update':a}); assert has(list_rules(),a) and not has(list_rules(),b); print('Inverse update/rollback passed',flush=True)
  check('POST','/control/rewrite/delete',a); assert list_rules()==baseline; print('Delete and exact baseline restoration passed',flush=True)
 finally:
  if cid:
   run(['docker','rm','-f','-v',cid])
   assert not run(['docker','ps','-aq','--filter','id='+cid]).stdout.strip()
   print('Disposable container and temporary state removed',flush=True)
if __name__=='__main__': main()
