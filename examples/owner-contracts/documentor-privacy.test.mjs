import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createSyntheticHarness, CONTRACT_VERSION } from '../synthetic/harness.mjs';
import { createDocumentorFormatsFixtureAdapter, DOCUMENTOR_PRIVACY_INTENT } from './documentor-formats.mjs';
import { createDocumentorIdentityFixtureReader } from '../identity-contracts/identity-verified-reader.mjs';
const raw=readFileSync(new URL('./documentor-formats-v0251.jsonl',import.meta.url),'utf8');
const bearer='a'.repeat(24)+'.'+'b'.repeat(24)+'.'+'c'.repeat(24);
const id='documentor.formats';
const denied={ok:false,error:{code:'denied'}};
function fixture({privacyPermit,transport=()=>raw,permit=()=>true,meshPermit=()=>true,verifyBearer=()=>true}={}) {
 const adapter=createDocumentorFormatsFixtureAdapter({transport,permit,securityPermit:()=>true,...(privacyPermit===undefined?{}:{privacyPermit})});
 const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[
  {id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
  adapters:{[id]:adapter},meshPermit,timeoutMs:150});
 return createDocumentorIdentityFixtureReader({harness,verifyBearer,timeoutMs:350,maxConcurrent:1});
}
test('missing, false, nonboolean or unavailable privacy decision denies before source access',async()=>{
 let reads=0;
 for(const privacyPermit of [undefined,()=>false,()=>1,()=>({allow:true}),()=>{throw Error('private');},async()=>{throw Error('private');}]){
  assert.deepEqual(await fixture({privacyPermit,transport:()=>{reads++;return raw;}}).read({bearer}),denied);
 }
 assert.equal(reads,0);
});
test('fixed purpose and recipient; minimal immutable decision inputs and output',async()=>{
 let decisions=0,reads=0;
 const r=await fixture({privacyPermit:(actor,intent,context)=>{
  decisions++;assert.equal(actor,'fixture.documentor-identity-verified');assert.deepEqual(intent,DOCUMENTOR_PRIVACY_INTENT);
  assert.equal(Object.isFrozen(intent),true);assert.equal(context.signal.aborted,false);
  assert.deepEqual(Object.keys(context),['signal']);assert.equal(JSON.stringify(intent).includes(bearer),false);
  return intent.purpose==='synthetic-documentor-formats-qualification' && intent.recipient==='local-mesh-status-projection';
 },transport:()=>{reads++;return raw;}}).read({bearer});
 assert.equal(r.ok,true);assert.equal(decisions,2);assert.equal(reads,1);
 assert.deepEqual(Object.keys(r.data).sort(),['observed_at','state']);
 assert.equal(JSON.stringify(r).includes('0.25.1'),false);
});
test('withdrawal during source call suppresses disclosure and later call is denied',async()=>{
 let allow=true,reads=0;
 const reader=fixture({privacyPermit:()=>allow,transport:()=>{reads++;allow=false;return raw;}});
 assert.deepEqual(await reader.read({bearer}),denied);
 assert.deepEqual(await reader.read({bearer}),denied);
 assert.equal(reads,1);
});
test('privacy allow cannot bypass Identity, Mesh, or owner denial',async()=>{
 let reads=0,decisions=0;
 for(const overrides of [{verifyBearer:()=>false},{meshPermit:()=>false},{permit:()=>false}]){
  assert.deepEqual(await fixture({...overrides,privacyPermit:()=>{decisions++;return true;},transport:()=>{reads++;return raw;}}).read({bearer}),denied);
 }
 assert.equal(reads,0);assert.equal(decisions,0);
});
test('caller cannot select purpose, recipient or consent; callback getters inert',async()=>{
 let decisions=0;
 const reader=fixture({privacyPermit:()=>{decisions++;return true;}});
 for(const input of [{bearer,purpose:'other'},{bearer,recipient:'external'},{bearer,consent:true}]){
  assert.deepEqual(await reader.read(input),denied);
 }
 assert.throws(()=>createDocumentorFormatsFixtureAdapter({transport:()=>raw,get privacyPermit(){decisions++;return ()=>true;}}));
 assert.equal(decisions,0);
});
test('privacy decision timeout cannot start source after late allow',async()=>{
 let resolve,entered,reads=0;
 const began=new Promise(r=>entered=r),pending=new Promise(r=>resolve=r);
 const reader=fixture({privacyPermit:()=>{entered();return pending;},transport:()=>{reads++;return raw;}});
 const call=reader.read({bearer});await began;
 const result=await call;assert.equal(result.ok,false);
 resolve(true);await new Promise(r=>setImmediate(r));
 assert.equal(reads,0);
});
