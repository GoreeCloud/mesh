import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createSandboxMonitorFixtureAdapter,projectSandboxMonitorReceipt} from './sandbox-monitor.mjs';
const id='ucli.sandbox.monitor';
const receipt={
  kind:'sandbox-lifecycle-snapshot-v1',observed:true,ok:true,
  scope:'local-aggregate-only',automatic_repair:false,
  counts:{active:0,transitioning:0,inactive:0,failed:0},idle:true
};
const body=x=>JSON.stringify(x,null,2)+'\n';
const now='2026-12-06T16:00:00.000Z';
function harness(options={},meshPermit=()=>true){
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createSandboxMonitorFixtureAdapter({transport:()=>body(receipt),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('fixed synthetic idle receipt projects status/time only',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
});
test('each independent gate denies before transport',async()=>{
  let calls=0;const transport=()=>{calls++;return body(receipt);};
  for(const field of ['permit','privacyPermit','securityPermit']){
    for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
      assert.equal((await read(harness({transport,[field]:deny}))).error.code,'denied');
  }
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('non-idle, failed, unavailable, extra fields and duplicate keys rejected',async()=>{
  for(const raw of [body({...receipt,counts:{...receipt.counts,active:1},idle:false}),body({...receipt,counts:{...receipt.counts,failed:1},idle:false,ok:false}),body({...receipt,observed:false,ok:false}),body({...receipt,automatic_repair:true}),body({...receipt,private:'synthetic-private-marker'}),body(receipt).replace('"observed": true','"observed": true, "observed": true'),body(receipt)+'\n','x'.repeat(2049),null]){
    assert.throws(()=>projectSandboxMonitorReceipt(raw));
    const r=await read(harness({transport:()=>raw}));
    assert.equal(r.ok,false);assert.equal(JSON.stringify(r).includes('synthetic-private-marker'),false);
  }
});
test('MCP refuses command, path, unit, repair, export and other inputs',async()=>{
  let calls=0;
  const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);return body(receipt);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  for(const input of [{command:'private'},{root:'private'},{unit:'private'},{repair:true},{export:'private'},{apply:true}])
    assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal(calls,0);
  const x=await bridge.callTool(tool,{},{});assert.deepEqual(JSON.parse(x.content[0].text),{evidence_status:'prototype',environment:'synthetic-local-only',state:'ok',observed_at:now});
  assert.equal(calls,1);
});
test('revocation, outage and recovery',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt);}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;assert.equal((await read(h)).ok,true);
  allow=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createSandboxMonitorFixtureAdapter({get transport(){throw Error('must not invoke');}}));
});
test('late authorization does not start transport',async()=>{
  let release,calls=0;const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(receipt);}});
  assert.equal((await read(h)).error.code,'timed_out');release(true);
  await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});
