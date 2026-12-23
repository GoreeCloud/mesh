import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createFleetSelectionFixtureAdapter,projectFleetReceipt} from './fleet-selection.mjs';
const id='ucli.fleet.selection', now='2026-12-06T17:00:00.000Z';
const ref=c=>({approval_sha256:c.repeat(64),slot:c.repeat(40)});
const receipt=(selection={active:ref('a'),previous:ref('b'),schema_version:1})=>({
 schema_version:1,kind:'ucli-fleet-selection',state_sha256:selection===null?'absent':createHash('sha256').update(JSON.stringify(selection)+'\n').digest('hex'),
 selection,applied:false,launcher_changed:false,activation_authorized:false,remote_execution_allowed:false});
const body=x=>JSON.stringify(x,null,2)+'\n';
function harness(options={},meshPermit=()=>true){
 return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
 adapters:{[id]:createFleetSelectionFixtureAdapter({transport:()=>body(receipt()),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('metadata only with previous, single and absent selection',async()=>{
 assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
 for(const s of [null,{active:ref('a'),previous:null,schema_version:1}]){
  assert.deepEqual((await read(harness({transport:()=>body(receipt(s))}))).data,{state:'degraded',observed_at:now});
 }
});
test('all four permission gates deny before transport',async()=>{
 let calls=0;const transport=()=>{calls++;return body(receipt());};
 for(const k of ['permit','privacyPermit','securityPermit'])for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
  assert.equal((await read(harness({transport,[k]:deny}))).error.code,'denied');
 assert.equal((await read(harness({transport},()=>false))).error.code,'denied');assert.equal(calls,0);
});
test('malformed, duplicate, contradictory and oversized receipts refused',async()=>{
 const x=receipt();
 for(const raw of [body({...x,private:'secret'}),body({...x,state_sha256:'0'.repeat(64)}),body({...x,remote_execution_allowed:true}),body({...x,applied:true}),body(receipt({active:ref('a'),previous:ref('a'),schema_version:1})),body(x).replace('"applied": false','"applied": false, "applied": false'),body(x)+'\n','x'.repeat(2049),null]){
  assert.throws(()=>projectFleetReceipt(raw));const result=await read(harness({transport:()=>raw}));assert.equal(result.ok,false);assert.equal(JSON.stringify(result).includes('secret'),false);
 }
});
test('bridge rejects paths, command and update arguments and redacts refs',async()=>{
 let calls=0;
 const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);return body(receipt());}});
 const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'}),tool=bridge.listTools()[0].name;
 for(const input of [{workspace:'private'},{command:'private'},{commit:'private'},{apply:true}])assert.equal((await bridge.callTool(tool,input,{})).isError,true);
 assert.equal(calls,0);const x=await bridge.callTool(tool,{},{});assert.equal(JSON.parse(x.content[0].text).state,'ok');assert.equal(JSON.stringify(x).includes('approval_sha256'),false);assert.equal(JSON.stringify(x).includes('a'.repeat(40)),false);assert.equal(calls,1);
});
test('outage, revocation, accessors and late permission',async()=>{
 let allow=true,available=false,calls=0;
 const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt());}});
 assert.equal((await read(h)).error.code,'unavailable');available=true;assert.equal((await read(h)).ok,true);allow=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
 assert.throws(()=>createFleetSelectionFixtureAdapter({get transport(){throw Error('must not invoke');}}));
 let release,late=0;const hold=new Promise(r=>release=r);
 const q=harness({permit:()=>hold,transport:()=>{late++;return body(receipt());}});
 assert.equal((await read(q)).error.code,'timed_out');release(true);await new Promise(r=>setImmediate(r));assert.equal(late,0);
});
