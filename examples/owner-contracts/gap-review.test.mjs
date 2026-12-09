import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createGapReviewFixtureAdapter,projectGapReviewReceipt} from './gap-review.mjs';
const id='ucli.capability.review-gaps';
const receipt={schema_version:1,kind:'local-gap-record-review',ok:true,record_count:1,
  claimed_status_counts:{open:0,'in-progress':1,blocked:0,verified:0},
  findings:[],claims_verified:false,remote_execution_allowed:false,production_authorized:false};
const body=x=>JSON.stringify(x,null,2)+'\n';
const now='2026-12-08T20:00:00.000Z';
function harness(options={},meshPermit=()=>true){
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createGapReviewFixtureAdapter({transport:()=>body(receipt),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('fixed tracked gap projects status only; not completion evidence',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
});
test('independent grants deny before transport',async()=>{
  let calls=0;const transport=()=>{calls++;return body(receipt);};
  for(const field of ['permit','privacyPermit','securityPermit'])
    for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
      assert.equal((await read(harness({transport,[field]:deny}))).error.code,'denied');
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('altered results, raw fields, duplicate keys and elevated claims denied',async()=>{
  for(const raw of [body({...receipt,private:'synthetic-private-marker'}),
    body({...receipt,claims_verified:true}),body({...receipt,production_authorized:true}),
    body({...receipt,remote_execution_allowed:true}),body({...receipt,record_count:0}),
    body({...receipt,findings:[{record:1,codes:['remediation-untracked']}]}),
    body({...receipt,claimed_status_counts:{open:0,'in-progress':0,blocked:0,verified:1}}),
    body(receipt).replace('"schema_version": 1','"schema_version": 1, "schema_version": 1'),
    body(receipt)+'\n','x'.repeat(2049),null]){
    assert.throws(()=>projectGapReviewReceipt(raw));
    const result=await read(harness({transport:()=>raw}));
    assert.equal(result.ok,false);assert.equal(JSON.stringify(result).includes('synthetic-private-marker'),false);
  }
});
test('MCP cannot select path, digest, records, work references or actor',async()=>{
  let calls=0;const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);return body(receipt);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});const tool=bridge.listTools()[0].name;
  for(const input of [{path:'private'},{digest:'private'},{records:[]},{work_refs:['private']},{actor:'private'},{command:'private'}])
    assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal(calls,0);
  const x=await bridge.callTool(tool,{},{});assert.equal(JSON.parse(x.content[0].text).state,'ok');
  for(const s of ['record_count','claimed_status_counts','work_refs','claims_verified'])assert.equal(JSON.stringify(x).includes(s),false);
  assert.equal(calls,1);
});
test('revocation, outage and recovery',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt);}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;assert.equal((await read(h)).ok,true);
  allow=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createGapReviewFixtureAdapter({get transport(){throw Error('must not invoke');}}));
});
test('late authorization does not start transport',async()=>{
  let release,calls=0;const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(receipt);}});
  assert.equal((await read(h)).error.code,'timed_out');release(true);
  await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});
