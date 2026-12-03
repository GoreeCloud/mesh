import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createSyntheticHarness, CONTRACT_VERSION } from '../synthetic/harness.mjs';
import { createDocumentorFormatsFixtureAdapter, DOCUMENTOR_SECURITY_INTENT } from './documentor-formats.mjs';
import { createDocumentorIdentityFixtureReader } from '../identity-contracts/identity-verified-reader.mjs';
const raw=readFileSync(new URL('./documentor-formats-v0251.jsonl',import.meta.url),'utf8');
const bearer='a'.repeat(24)+'.'+'b'.repeat(24)+'.'+'c'.repeat(24);
const id='documentor.formats';
const denied={ok:false,error:{code:'denied'}};
function fixture({securityPermit,transport=()=>raw,permit=()=>true,meshPermit=()=>true,verifyBearer=()=>true,privacyPermit=()=>true}={}) {
 const adapter=createDocumentorFormatsFixtureAdapter({transport,permit,privacyPermit,...(securityPermit===undefined?{}:{securityPermit})});
 const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[
  {id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
  adapters:{[id]:adapter},meshPermit,timeoutMs:150});
 return createDocumentorIdentityFixtureReader({harness,verifyBearer,timeoutMs:350,maxConcurrent:1});
}
test('security denies absent, ambiguous, unhealthy, threat, and scan-only decisions',async()=>{
 let reads=0;
 for(const securityPermit of [undefined,()=>false,()=>1,()=>({state:'ok'}),()=>({verdict:'clean'}),()=>({verdict:'malicious'}),()=> 'suspicious',()=>{throw Error('private');},async()=>{throw Error('private');}]){
  assert.deepEqual(await fixture({securityPermit,transport:()=>{reads++;return raw;}}).read({bearer}),denied);
 }
 assert.equal(reads,0);
});
test('fixed immutable security input and minimized output',async()=>{
 let decisions=0,reads=0;
 const r=await fixture({securityPermit:(actor,intent,context)=>{
  decisions++;assert.equal(actor,'fixture.documentor-identity-verified');
  assert.deepEqual(intent,DOCUMENTOR_SECURITY_INTENT);assert.equal(Object.isFrozen(intent),true);
  assert.deepEqual(Object.keys(context),['signal']);assert.equal(context.signal.aborted,false);
  assert.equal(JSON.stringify(intent).includes(bearer),false);
  return intent.operation==='documentor.formats.read' && intent.transport==='owner-local-synthetic-stdio';
 },transport:()=>{reads++;return raw;}}).read({bearer});
 assert.equal(r.ok,true);assert.equal(decisions,2);assert.equal(reads,1);
 assert.deepEqual(Object.keys(r.data).sort(),['observed_at','state']);
 assert.equal(JSON.stringify(r).includes(DOCUMENTOR_SECURITY_INTENT.responseDigest),false);
});
test('security withdrawal while source runs blocks result and subsequent call',async()=>{
 let allow=true,reads=0;
 const reader=fixture({securityPermit:()=>allow,transport:()=>{reads++;allow=false;return raw;}});
 assert.deepEqual(await reader.read({bearer}),denied);
 assert.deepEqual(await reader.read({bearer}),denied);
 assert.equal(reads,1);
});
test('security allow cannot override Identity, Mesh, source owner or GoreeShield',async()=>{
 let reads=0,decisions=0;
 for(const overrides of [{verifyBearer:()=>false},{meshPermit:()=>false},{permit:()=>false},{privacyPermit:()=>false}]){
  assert.deepEqual(await fixture({...overrides,securityPermit:()=>{decisions++;return true;},transport:()=>{reads++;return raw;}}).read({bearer}),denied);
 }
 assert.equal(reads,0);assert.equal(decisions,0);
});
test('caller cannot override security policy, operation, digest or verdict; getter inert',async()=>{
 let decisions=0;
 const reader=fixture({securityPermit:()=>{decisions++;return true;}});
 for(const input of [{bearer,securityPermit:true},{bearer,operation:'write'},{bearer,responseDigest:'other'},{bearer,verdict:'clean'}]){
  assert.deepEqual(await reader.read(input),denied);
 }
 assert.throws(()=>createDocumentorFormatsFixtureAdapter({transport:()=>raw,get securityPermit(){decisions++;return ()=>true;}}));
 assert.equal(decisions,0);
});
test('late security approval after timeout cannot start source',async()=>{
 let resolve,entered,reads=0;
 const began=new Promise(r=>entered=r),pending=new Promise(r=>resolve=r);
 const reader=fixture({securityPermit:()=>{entered();return pending;},transport:()=>{reads++;return raw;}});
 const call=reader.read({bearer});await began;
 assert.equal((await call).ok,false);
 resolve(true);await new Promise(r=>setImmediate(r));
 assert.equal(reads,0);
});
