// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { request } from 'node:http';
import { spawn } from 'node:child_process';
import { startCapabilityHttpFixture } from './capability-http.mjs';
const path = '/nexus/0.1/capabilities';
const alpha = 'mesh__fixture_alpha_status__status_read';
const beta = 'mesh__fixture_beta_status__status_read';
const credentials = () => ({alphaToken:randomBytes(32).toString('hex'),betaToken:randomBytes(32).toString('hex')});
async function fixture(t) {
  const keys = credentials();
  const server = await startCapabilityHttpFixture(keys);
  t.after(()=>server.close());
  const call=(route=path,token=keys.alphaToken,options={})=>fetch(server.origin+route,{
    ...options,headers:{Authorization:'Bearer '+token,...options.headers},redirect:'error',signal:AbortSignal.timeout(5000),
  });
  return {...keys,...server,call};
}
test('requires two distinct explicit fixture credentials',async()=>{
  await assert.rejects(startCapabilityHttpFixture(),TypeError);
  const {alphaToken}=credentials();
  await assert.rejects(startCapabilityHttpFixture({alphaToken,betaToken:alphaToken}),TypeError);
});
test('Node client discovers and reads only its own capability',async t=>{
  const f=await fixture(t);
  for(const [token,id,other] of [[f.alphaToken,alpha,beta],[f.betaToken,beta,alpha]]) {
    const r=await f.call(path,token);
    assert.equal(r.status,200); assert.equal(r.headers.get('cache-control'),'no-store');
    assert.deepEqual((await r.json()).capabilities.map(c=>c.id),[id]);
    const read=await f.call(path+'/'+id,token);
    assert.equal(read.status,200); assert.equal((await read.json()).data.environment,'synthetic-local-only');
    const denied=await f.call(path+'/'+other,token), missing=await f.call(path+'/unknown',token);
    assert.equal(denied.status,404); assert.equal(missing.status,404);
    assert.deepEqual(await denied.json(),await missing.json());
  }
});
test('auth, route, method, body and origin failures are closed',async t=>{
  const f=await fixture(t);
  const noAuth=await fetch(f.origin+path);
  assert.equal(noAuth.status,401); assert.equal(noAuth.headers.get('www-authenticate'),'Bearer');
  assert.equal((await f.call(path,'0'.repeat(64))).status,401);
  assert.equal((await f.call(path+'?actor=fixture.reader')).status,404);
  assert.equal((await f.call(path+'/%61')).status,404);
  assert.equal((await f.call('/nexus/1.0/capabilities')).status,404);
  const method=await f.call(path,f.alphaToken,{method:'POST'});
  assert.equal(method.status,405); assert.equal(method.headers.get('allow'),'GET, HEAD');
  assert.equal((await f.call(path,f.alphaToken,{method:'POST',body:'actor=fixture.reader'})).status,400);
  assert.equal((await f.call(path,f.alphaToken,{headers:{Origin:'https://example.invalid'}})).status,400);
  assert.equal((await f.call(path,f.alphaToken,{headers:{'X-Forwarded-For':'127.0.0.1'}})).status,400);
  const head=await f.call(path,f.alphaToken,{method:'HEAD'});
  assert.equal(head.status,200); assert.equal(await head.text(),'');
});
test('raw HTTP duplicate auth and host mismatch are rejected',async t=>{
  const f=await fixture(t);
  const raw = headers=>new Promise((resolve,reject)=>{
    const req=request(f.origin+path,{headers,timeout:4000},res=>{res.resume();res.on('end',()=>resolve(res.statusCode));});
    req.on('error',reject);req.on('timeout',()=>req.destroy(Error('timeout')));req.end();
  });
  assert.equal(await raw(['Host',new URL(f.origin).host,'Authorization','Bearer '+f.alphaToken,'Authorization','Bearer '+f.betaToken]),401);
  assert.equal(await raw({Host:'example.invalid',Authorization:'Bearer '+f.alphaToken}),400);
});
test('independent Python client conforms over actual loopback HTTP',async t=>{
  const f=await fixture(t);
  const result=await new Promise((resolve,reject)=>{
    const child=spawn('python3',[new URL('./capability-http-client.py',import.meta.url).pathname],{stdio:['pipe','pipe','pipe'],timeout:10000});
    let output='',errors='';
    child.stdout.on('data',x=>output+=x);
    child.stderr.on('data',x=>errors+=x);
    child.on('error',reject);child.on('close',code=>resolve({code,output,errors}));
    child.stdin.end(JSON.stringify({origin:f.origin,token:f.betaToken}));
  });
  assert.equal(result.code,0,result.errors); assert.match(result.output,/conformance passed/);
});
