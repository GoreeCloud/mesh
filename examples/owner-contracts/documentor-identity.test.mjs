import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createSyntheticHarness, CONTRACT_VERSION } from '../synthetic/harness.mjs';
import { createDocumentorFormatsFixtureAdapter } from './documentor-formats.mjs';
import { createDocumentorIdentityFixtureReader, createIdentityVerifiedFixtureReader } from '../identity-contracts/identity-verified-reader.mjs';

const raw=readFileSync(new URL('./documentor-formats-v0251.jsonl',import.meta.url),'utf8');
const bearer='a'.repeat(24)+'.'+'b'.repeat(24)+'.'+'c'.repeat(24);
const denied={ok:false,error:{code:'denied'}};
const expectedScope={tenantId:'synthetic-family',resource:'documentor.formats',action:'read'};
const id='documentor.formats';
function fixture({verifyBearer=()=>false,meshPermit=()=>true,permit=()=>true,privacyPermit=()=>true,securityPermit=()=>true,transport=()=>raw}={}) {
  const harness=createSyntheticHarness({
    manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[
      {id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createDocumentorFormatsFixtureAdapter({transport,permit,privacyPermit,securityPermit})},
    meshPermit,timeoutMs:150,
  });
  return createDocumentorIdentityFixtureReader({harness,verifyBearer,timeoutMs:350,maxConcurrent:1});
}
test('fixed Documentor resource, no credential forwarding, distinct owner and Mesh grants',async()=>{
  let verified=0,mesh=0,owner=0,reads=0;
  const reader=fixture({
    verifyBearer:(token,scope,context)=>{
      verified++;assert.equal(token,bearer);assert.deepEqual(scope,expectedScope);
      assert.equal(Object.isFrozen(scope),true);assert.equal(context.signal.aborted,false);return true;
    },
    meshPermit:(actor,capability)=>{mesh++;assert.equal(actor,'fixture.documentor-identity-verified');assert.equal(capability.id,id);return true;},
    permit:(actor,capability)=>{owner++;assert.equal(actor,'fixture.documentor-identity-verified');assert.equal(capability.id,id);return true;},
    transport:params=>{reads++;assert.deepEqual(Object.keys(params).sort(),['signal','tool']);return raw;},
  });
  const result=await reader.read({bearer});
  assert.equal(result.ok,true);
  assert.deepEqual([verified,mesh,owner,reads],[1,2,2,1]);
  assert.equal(JSON.stringify(result).includes(bearer),false);
  assert.equal(JSON.stringify(result).includes('0.25.1'),false);
});
test('wrong resource, false, throwing, nonboolean Identity deny before owner read',async()=>{
  let reads=0;
  for(const verifyBearer of [()=>false,()=>1,()=>{throw Error('secret');},(_token,scope)=>scope.resource==='wardveil.status']) {
    const result=await fixture({verifyBearer,transport:()=>{reads++;return raw;}}).read({bearer});
    assert.deepEqual(result,denied);
  }
  assert.equal(reads,0);
});
test('Identity allow cannot override Mesh or source permit; revoked Identity is rechecked',async()=>{
  let allow=true,reads=0;
  const transport=()=>{reads++;return raw;};
  for(const policies of [{meshPermit:()=>false},{permit:()=>false}]) {
    assert.deepEqual(await fixture({verifyBearer:()=>true,transport,...policies}).read({bearer}),denied);
  }
  const reader=fixture({verifyBearer:()=>allow,transport});
  assert.equal((await reader.read({bearer})).ok,true);
  allow=false;
  assert.deepEqual(await reader.read({bearer}),denied);
  assert.equal(reads,1);
});
test('caller cannot override tenant, resource, action, actor or verifier; getters inert',async()=>{
  let called=0;
  const reader=fixture({verifyBearer:()=>{called++;return true;}});
  for(const input of [{bearer,resource:'wardveil.status'},{bearer,tenantId:'other'},{bearer,action:'write'},{bearer,actor:'admin'},{bearer,verifyBearer:()=>true},{get bearer(){called++;return bearer;}},{bearer:'invalid'}]) {
    assert.deepEqual(await reader.read(input),denied);
  }
  assert.equal(called,0);
});
test('cancellation while verifier pending suppresses late owner access',async()=>{
  const ctl=new AbortController();let start,finish,reads=0;
  const began=new Promise(r=>start=r),hold=new Promise(r=>finish=r);
  const reader=fixture({verifyBearer:async()=>{start();await hold;return true;},transport:()=>{reads++;return raw;}});
  const pending=reader.read({bearer},{signal:ctl.signal});
  await began;ctl.abort();assert.deepEqual(await pending,denied);
  finish();await new Promise(r=>setImmediate(r));
  assert.equal(reads,0);
});
test('Documentor and legacy Wardveil share verifier admission capacity',async()=>{
  const held=[];let started=0;
  const harness={discover:()=>[],read:()=>{throw Error('must not read');}};
  const verifyBearer=()=>{started++;return new Promise(resolve=>held.push(resolve));};
  const options={harness,verifyBearer,timeoutMs:800,maxConcurrent:1};
  const pending=Array.from({length:8},(_,i)=>(i%2?createIdentityVerifiedFixtureReader:createDocumentorIdentityFixtureReader)(options).read({bearer}));
  await new Promise(r=>setImmediate(r));assert.equal(started,8);
  for(const factory of [createIdentityVerifiedFixtureReader,createDocumentorIdentityFixtureReader]) {
    assert.deepEqual(await factory(options).read({bearer}),denied);
  }
  assert.equal(started,8);
  for(const resolve of held) resolve(false);
  assert.deepEqual(await Promise.all(pending),Array(8).fill(denied));
});
