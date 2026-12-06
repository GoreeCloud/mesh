import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness, CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createIncidentFixtureAdapter,projectIncidentReceipt} from './incident-validation.mjs';
const id='ucli.incident.validate';
const receipt={schema_version:1,valid:true,recorded_status:'open',events_checked:1};
const body=x=>JSON.stringify(x,null,2)+'\n';
const now='2026-12-06T14:00:00.000Z';
function harness(options={},meshPermit=()=>true) {
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
  adapters:{[id]:createIncidentFixtureAdapter({transport:()=>body(receipt),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('clean and changed receipts project only status',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
  const changed={schema_version:1,valid:false,reason:'chronology'};
  assert.deepEqual((await read(harness({transport:()=>body(changed)}))).data,{state:'degraded',observed_at:now});
});
test('independent grants deny before transport',async()=>{
  let calls=0;const transport=()=>{calls++;return body(receipt);};
  for(const field of ['permit','privacyPermit','securityPermit']) {
    for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
      assert.equal((await read(harness({transport,[field]:deny}))).error.code,'denied');
  }
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('malformed, duplicate, refused and contradictory receipts fail closed',async()=>{
  for(const raw of [body({...receipt,private:'secret'}),body({...receipt,valid:false}),body({...receipt,recorded_status:'fixed-and-verified'}),body({...receipt,events_checked:65}),body({...receipt,recorded_status:'unknown'}),body({schema_version:1,valid:false,reason:'private-secret'}),body(receipt).replace('"valid": true','"valid": true, "valid": true'),body(receipt)+'\n','x'.repeat(513),null]){
    assert.throws(()=>projectIncidentReceipt(raw));
    const x=await read(harness({transport:()=>raw}));
    assert.equal(x.ok,false);assert.equal(JSON.stringify(x).includes('secret'),false);
  }
});
test('bridge denies caller path or record and projects no counts',async()=>{
  let calls=0;
  const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);return body(receipt);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  for(const input of [{path:'private'},{record:'private'},{command:'private'}]) assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal(calls,0);
  const x=await bridge.callTool(tool,{},{});assert.equal(JSON.parse(x.content[0].text).state,'ok');
  assert.equal(JSON.stringify(x).includes('events_checked'),false);
  assert.equal(calls,1);
});
test('owner revocation, outage, recovery and accessor rejection',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt);}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;
  assert.equal((await read(h)).ok,true);allow=false;
  assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createIncidentFixtureAdapter({get transport(){throw Error('must not invoke');}}));
});
test('late permission does not start transport after deadline',async()=>{
  let release,calls=0;
  const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(receipt);}});
  assert.equal((await read(h)).error.code,'timed_out');
  release(true);await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});

test('all valid lifecycle states project identical status without closure claims',async()=>{
  for(const [recorded_status,events_checked] of [['open',1],['investigating',2],['blocked',2],['fixed-and-verified',5],['workaround-validated',5]]) {
    const response=await read(harness({transport:()=>body({schema_version:1,valid:true,recorded_status,events_checked})}));
    assert.deepEqual(response.data,{state:'ok',observed_at:now});
    assert.equal(JSON.stringify(response).includes(recorded_status),false);
  }
});

test('receipt retention cannot be invoked through validator grants',async()=>{
  let calls=0;
  const h=harness({transport:()=>{calls++;return body(receipt);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tools=bridge.listTools();
  assert.equal(tools.length,1);
  assert.equal(JSON.stringify(tools).includes('incident.retain'),false);
  const tool=tools[0].name;
  for(const input of [{source:'fixture'},{destination:'fixture'},{apply:true},{operation:'retain'},{source:'fixture',destination:'fixture',apply:true}])
    assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal((await h.read({actor:'fixture.reader',capabilityId:'ucli.incident.retain',operation:'status.read'})).ok,false);
  assert.equal((await h.read({actor:'fixture.reader',capabilityId:id,operation:'retain'})).ok,false);
  assert.equal(calls,0);
  assert.equal((await read(h)).ok,true);
  assert.equal(calls,1);
});
