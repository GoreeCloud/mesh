import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness, CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createWikiAuditFixtureAdapter,projectWikiReceipt} from './wiki-audit.mjs';
const id='ucli.wiki.audit';
const receipt={schema_version:1,ok:true,status:'complete',files_expected:1,files_verified:1,missing:0,changed:0,invalid:0,unexpected:0,links_checked:1,links_missing:0,links_invalid:0,links_skipped:0};
const body=x=>JSON.stringify(x,null,2)+'\n';
const now='2026-12-06T14:00:00.000Z';
function harness(options={},meshPermit=()=>true) {
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
  adapters:{[id]:createWikiAuditFixtureAdapter({transport:()=>body(receipt),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('clean and changed receipts project only status',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
  const changed={...receipt,ok:false,files_verified:0,changed:1};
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
  for(const raw of [body({...receipt,private:'secret'}),body({...receipt,ok:false}),body({...receipt,status:'refused'}),body({...receipt,files_expected:513}),body({...receipt,links_checked:8193}),body(receipt).replace('"ok": true','"ok": true, "ok": true'),body(receipt)+'\n','x'.repeat(2049),null]){
    assert.throws(()=>projectWikiReceipt(raw));
    const x=await read(harness({transport:()=>raw}));
    assert.equal(x.ok,false);assert.equal(JSON.stringify(x).includes('secret'),false);
  }
});
test('bridge denies caller path or manifest and projects no counts',async()=>{
  let calls=0;
  const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);return body(receipt);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  for(const input of [{root:'private'},{manifest:'private'},{command:'private'}]) assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal(calls,0);
  const x=await bridge.callTool(tool,{},{});assert.equal(JSON.parse(x.content[0].text).state,'ok');
  assert.equal(JSON.stringify(x).includes('files_verified'),false);
  assert.equal(calls,1);
});
test('owner revocation, outage, recovery and accessor rejection',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt);}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;
  assert.equal((await read(h)).ok,true);allow=false;
  assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createWikiAuditFixtureAdapter({get transport(){throw Error('must not invoke');}}));
});
test('late permission does not start transport after deadline',async()=>{
  let release,calls=0;
  const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(receipt);}});
  assert.equal((await read(h)).error.code,'timed_out');
  release(true);await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});
