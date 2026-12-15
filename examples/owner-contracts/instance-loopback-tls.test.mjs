import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:https';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInstanceLoopbackTLS } from './instance-loopback-tls.mjs';

const signal = () => new AbortController().signal;
const config = (id, port) => {
  const origin = 'https://' + id + '.example:' + port;
  return { instanceId: id, origin, credentialBinding: { instanceId: id, origin, credentialRef: id + '-ref' } };
};
const intent = c => ({ instanceId: c.instanceId, origin: c.origin, credentialRef: c.credentialBinding.credentialRef, redirect: false });

function cert(dir, id, suffix) {
  const key = join(dir, suffix + '.key'), crt = join(dir, suffix + '.crt');
  execFileSync('openssl', ['req','-x509','-newkey','rsa:2048','-nodes','-days','1',
    '-subj','/CN='+id+'.example','-addext','subjectAltName=DNS:'+id+'.example',
    '-keyout',key,'-out',crt], {stdio:'ignore',timeout:15000});
  return { key: readFileSync(key), cert: readFileSync(crt,'utf8') };
}
async function server(pair, handler) {
  const s = createServer(pair, handler);
  const sockets = new Set();
  let accepted = 0;
  s.on('connection', socket => {
    accepted++;
    sockets.add(socket);
    socket.once('close', () => sockets.delete(socket));
  });
  await new Promise((resolve,reject) => { s.once('error',reject); s.listen(0,'127.0.0.1',resolve); });
  return {port:s.address().port, accepted:()=>accepted, close:async()=>{for(const socket of sockets) socket.destroy(); await new Promise(r=>s.close(r));}};
}

test('real isolated TLS peers, fixed route, certificate and no redirect forwarding', {timeout:45000}, async () => {
  const dir = mkdtempSync(join(tmpdir(),'mesh-instance-tls-'));
  const servers = [];
  try {
    const a = cert(dir,'fixture-a','a'), b = cert(dir,'fixture-b','b'), impostor = cert(dir,'fixture-a','other-a');
    const counts = {a:0,b:0,impostor:0};
    let mode='ok';
    const sb = await server(b,(req,res)=>{
      counts.b++;
      assert.equal(req.headers['x-mesh-fixture'],'fixture-b-ref');
      res.end('{}');
    }); servers.push(sb);
    const sa = await server(a,(req,res)=>{
      counts.a++;
      assert.equal(req.headers['x-mesh-fixture'],'fixture-a-ref');
      assert.equal(req.method,'GET');
      assert.equal(req.url,'/healthz');
      if(mode==='redirect') {res.writeHead(302,{Location:'https://fixture-b.example:'+sb.port+'/healthz'});res.end();}
      else if(mode==='oversize') res.end('x'.repeat(257));
      else if(mode==='stall') return;
      else res.end('{}');
    }); servers.push(sa);
    const si = await server(impostor,(_req,res)=>{counts.impostor++;res.end('{}');}); servers.push(si);
    const connections = () => [sa.accepted(), sb.accepted(), si.accepted()];
    const ca=config('fixture-a',sa.port), cb=config('fixture-b',sb.port);
    const pa=createInstanceLoopbackTLS(ca,a.cert), pb=createInstanceLoopbackTLS(cb,b.cert);
    assert.equal((await pa(intent(ca),signal())).ok,true);
    assert.equal((await pb(intent(cb),signal())).ok,true);
    // Count accepted transports separately from HTTP handlers: a rejected
    // handshake can have a socket without ever receiving an HTTP request.
    assert.deepEqual(connections(),[1,1,0]);
    for(const bad of [intent(cb),{...intent(ca),redirect:true},{...intent(ca),credentialRef:'fixture-b-ref'}]) {
      assert.equal((await pa(bad,signal())).ok,false);
    }
    assert.deepEqual(counts,{a:1,b:1,impostor:0});
    assert.deepEqual(connections(),[1,1,0]);
    // Same DNS name, wrong independently generated leaf, on the enrolled port.
    const wrong=config('fixture-a',si.port);
    assert.equal((await createInstanceLoopbackTLS(wrong,a.cert)(intent(wrong),signal())).ok,false);
    assert.deepEqual(connections(),[1,1,1]);
    assert.equal((await createInstanceLoopbackTLS(ca,b.cert)(intent(ca),signal())).ok,false);
    assert.equal(counts.impostor,0);
    assert.deepEqual(connections(),[1,1,1]);
    mode='redirect';
    assert.equal((await pa(intent(ca),signal())).ok,false);
    assert.deepEqual(counts,{a:2,b:1,impostor:0});
    assert.deepEqual(connections(),[2,1,1]);
    mode='oversize';
    assert.equal((await pa(intent(ca),signal())).ok,false);
    mode='stall';
    assert.equal((await pa(intent(ca),signal())).ok,false);
    assert.deepEqual(connections(),[4,1,1]);
    const controller=new AbortController();controller.abort();
    assert.equal((await pa(intent(ca),controller.signal)).ok,false);
    assert.deepEqual(connections(),[4,1,1]);
    mode='ok';
    assert.equal((await pa(intent(ca),signal())).ok,true);
    assert.deepEqual(counts,{a:5,b:1,impostor:0});
    const external={...ca,origin:'https://other.example:8443',credentialBinding:{...ca.credentialBinding,origin:'https://other.example:8443'}};
    assert.equal((await createInstanceLoopbackTLS(external,a.cert)(intent(external),signal())).ok,false);
    assert.deepEqual(connections(),[5,1,1]);
  } finally {
    await Promise.all(servers.map(s=>s.close()));
    rmSync(dir,{recursive:true,force:true});
  }
});
