import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createContextSourceFixtureAdapter,projectContextReceipt,CONTEXT_SOURCE_CONTRACT} from './context-source.mjs';

const id=CONTEXT_SOURCE_CONTRACT.capability;
const clean={state:'verified-local-snapshot',root_records:6,discovery_records:2,records_verified:8,permissions_granted:false,provider_transmission_authorized:false,repository_instruction_review_complete:false};
const body=x=>JSON.stringify(x)+'\n';
const now='2026-12-06T17:00:00.000Z';
function harness(options={},meshPermit=()=>true) {
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createContextSourceFixtureAdapter({transport:()=>body(clean),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id});
test('canonical synthetic success is minimized',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
  assert.equal(projectContextReceipt(body(clean)),'ok');
});
test('refusal, unknown, private and contradictory receipts fail closed',async()=>{
  for(const raw of [body({...clean,state:'refused'}),body({...clean,records_verified:7}),body({...clean,root_records:5}),body({...clean,permissions_granted:true}),body({...clean,provider_transmission_authorized:true}),body({...clean,repository_instruction_review_complete:true}),body({...clean,content:'fictional secret'}),body({...clean,config:'fictional path'}),body(clean).replace('"root_records":6','"root_records":6,"root_records":6'),JSON.stringify(clean,null,2)+'\n',body(clean)+'\n',null,'x'.repeat(513)]) {
    assert.throws(()=>projectContextReceipt(raw),/context status unavailable/);
    const result=await read(harness({transport:()=>raw}));
    assert.equal(result.error.code,'unavailable');
    assert.equal(JSON.stringify(result).includes('fictional'),false);
  }
});
test('missing, invalid and independent grants deny before transport',async()=>{
  let calls=0;
  const transport=()=>{calls++;return body(clean);};
  const bare=createContextSourceFixtureAdapter({transport});
  assert.equal(await bare.authorize('fixture.reader',{id}),false);
  for(const field of ['permit','privacyPermit','securityPermit']) for(const deny of [()=>false,()=>1,()=>{throw Error('fictional');}]) {
    assert.equal((await read(harness({transport,[field]:deny}))).error.code,'denied');
  }
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('MCP-shaped bridge accepts no caller-supplied acquisition inputs',async()=>{
  let calls=0;
  const h=harness({transport:args=>{calls++;assert.deepEqual(Object.keys(args).sort(),['signal','tool']);assert.equal(args.tool,id);return body(clean);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const name=bridge.listTools()[0].name;
  for(const args of [{config:'fictional'},{root:'fictional'},{manifest:'fictional'},{command:'fictional'},{pin:'fictional'},{actor:'fixture.admin'},{approved:true},{content:'fictional'}]) assert.equal((await bridge.callTool(name,args,{})).isError,true);
  assert.equal(calls,0);
  const result=await bridge.callTool(name,{},{});
  assert.deepEqual(JSON.parse(result.content[0].text),{evidence_status:'prototype',environment:'synthetic-local-only',state:'ok',observed_at:now});
  assert.equal(calls,1);
});
test('outage, recovery, revocation and invalid clock',async()=>{
  let allowed=true,available=false,calls=0;
  const h=harness({permit:()=>allowed,transport:()=>{calls++;if(!available)throw Error('fictional private');return body(clean);}});
  assert.equal((await read(h)).error.code,'unavailable');
  available=true;assert.equal((await read(h)).ok,true);
  allowed=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.equal((await read(harness({clock:()=> 'fictional'}))).error.code,'unavailable');
});
test('accessors and unknown options refused without invoking accessor',()=>{
  let invoked=false;
  assert.throws(()=>createContextSourceFixtureAdapter({get transport(){invoked=true;return ()=>body(clean);}}));
  assert.equal(invoked,false);
  assert.throws(()=>createContextSourceFixtureAdapter({transport:()=>body(clean),config:()=>{}}));
});
test('late permit and late receipt do not publish a successful observation',async()=>{
  let release,calls=0;const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(clean);}});
  assert.equal((await read(h)).error.code,'timed_out');release(true);await new Promise(r=>setImmediate(r));assert.equal(calls,0);
  let finish,clockCalls=0;const pending=new Promise(r=>finish=r);
  const late=harness({transport:()=>pending,clock:()=>{clockCalls++;return now;}});
  assert.equal((await read(late)).error.code,'timed_out');finish(body(clean));await new Promise(r=>setImmediate(r));assert.equal(clockCalls,0);
});
