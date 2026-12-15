import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createDocumentorMetadataFixtureAdapter,projectMetadataReceipt,DOCUMENTOR_METADATA_CONTRACT} from './documentor-metadata.mjs';
const id=DOCUMENTOR_METADATA_CONTRACT.capability;
const receipt={schema_version:1,fields:{revision:'valid',timestamp:'valid'},ok:true,scope:'structural control-table validation; not proof of historical edit time'};
const body=x=>JSON.stringify(x);
const now='2026-12-08T23:10:00.000Z';
function harness(options={},meshPermit=()=>true) {
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createDocumentorMetadataFixtureAdapter({transport:()=>body(receipt),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('valid and noncompliant reports project only status',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
  const invalid={...receipt,fields:{revision:'valid',timestamp:'invalid'},ok:false};
  assert.deepEqual((await read(harness({transport:()=>body(invalid)}))).data,{state:'degraded',observed_at:now});
});
test('all independent permits deny before I/O',async()=>{
  let calls=0;const transport=()=>{calls++;return body(receipt);};
  for(const field of ['permit','privacyPermit','securityPermit'])
    for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
      assert.equal((await read(harness({transport,[field]:deny}))).error.code,'denied');
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('malformed, extra, duplicate and contradictory reports refuse',async()=>{
  for(const raw of [body({...receipt,private:'secret'}),body({...receipt,ok:false}),body({...receipt,fields:{revision:'future',timestamp:'valid'}}),body({...receipt,fields:{...receipt.fields,secret:'private'}}),body(receipt).replace('"ok":true','"ok":true,"ok":true'),body(receipt)+'\n','x'.repeat(2049),null]){
    assert.throws(()=>projectMetadataReceipt(raw));
    const x=await read(harness({transport:()=>raw}));assert.equal(x.ok,false);
    assert.equal(JSON.stringify(x).includes('secret'),false);
  }
});
test('bridge refuses path, digest, write and history arguments',async()=>{
  let calls=0;
  const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);assert.equal(p.tool,'document_check_metadata');return body(receipt);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  for(const input of [{path:'private.md'},{expected:'x'},{apply:true},{previous:'private.md'},{text:'private'}]) assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal(calls,0);
  const x=await bridge.callTool(tool,{},{});assert.equal(JSON.parse(x.content[0].text).state,'ok');
  assert.equal(JSON.stringify(x).includes('fields'),false);
  assert.equal(calls,1);
});
test('revocation and outage recovery',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt);}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;
  assert.equal((await read(h)).ok,true);allow=false;
  assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createDocumentorMetadataFixtureAdapter({get transport(){throw Error('must not invoke');}}));
});
test('late permit cannot start transport after deadline',async()=>{
  let release,calls=0;const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(receipt);}});
  assert.equal((await read(h)).error.code,'timed_out');
  release(true);await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});
