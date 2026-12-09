import test from 'node:test';
import assert from 'node:assert/strict';
import { createSyntheticHarness, CONTRACT_VERSION } from '../synthetic/harness.mjs';
import { createCliAdmStatusFixtureAdapter, API_WIRE, MCP_WIRE } from './cli-adm-status.mjs';
const id='cli-adm.status';
const clock=()=> '2026-12-03T00:00:00.000Z';
const allowed=()=>true;
function harness(options={},meshPermit=allowed) {
 const adapter=createCliAdmStatusFixtureAdapter({transport:({profile})=>profile==='api'?API_WIRE:MCP_WIRE,permit:allowed,privacyPermit:allowed,securityPermit:allowed,clock,...options});
 return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[
 {id,owner:'cli-adm',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit,timeoutMs:200});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('source exact wire, minimal projection',async()=>{
 const r=await read(harness());
 assert.equal(r.ok,true);
 assert.deepEqual(r.data,{state:'ok',observed_at:clock()});
});
test('default deny and all four independent gates before transport',async()=>{
 let calls=0; const transport=()=>{calls++;return API_WIRE;};
 for (const key of ['permit','privacyPermit','securityPermit']) {
  for (const deny of [undefined,()=>false,()=>1,()=>({state:'ok'}),()=>{throw Error('private');}]) {
   // Missing permit uses the adapter default, not a success decision.
   if (deny===undefined) continue;
   assert.equal((await read(harness({transport,[key]:deny}))).error.code,'denied');
  }
 }
 assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
 const a=createCliAdmStatusFixtureAdapter({transport});
 assert.equal(await a.authorize('fixture.reader',{},undefined),false);
 assert.equal(calls,0);
});
test('malformed, duplicate, extra, oversized or wrong-scope replies fail closed',async()=>{
 for(const raw of [API_WIRE.replace('"id":1,"state"','"id":2,"state"'),API_WIRE.replace('"priority":5','"priority":5,"priority":5'),
  API_WIRE.replace('"priority":5','"priority":5,"url":"secret"'),API_WIRE+'\n','x'.repeat(65537),null]){
  const r=await read(harness({transport:()=>raw}));assert.equal(r.ok,false);assert.equal(JSON.stringify(r).includes('secret'),false);
 }
 assert.equal((await read(harness({transport:({profile})=>profile==='api'?API_WIRE:MCP_WIRE.replace('"isError":false','"isError":true')}))).ok,false);
});
test('revocation before projection, no cached permission',async()=>{
 let permitted=true,calls=0;
 const h=harness({securityPermit:()=>permitted,transport:({profile})=>{calls++;permitted=false;return profile==='api'?API_WIRE:MCP_WIRE;}});
 assert.equal((await read(h)).error.code,'denied');
 assert.equal((await read(h)).error.code,'denied');
 assert.equal(calls,2);
});
test('reject accessor options without executing getters, pre-aborted context',async()=>{
 let calls=0;
 assert.throws(()=>createCliAdmStatusFixtureAdapter({get transport(){calls++;return ()=>API_WIRE;}}));
 const a=createCliAdmStatusFixtureAdapter({transport:()=>{calls++;return API_WIRE;}});
 const c=new AbortController();c.abort();
 assert.equal(await a.authorize('fixture.reader',{}, {signal:c.signal}),false);
 await assert.rejects(a.readStatus({signal:c.signal}));
 assert.equal(calls,0);
});
