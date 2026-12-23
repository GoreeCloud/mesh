import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createCredentialFixtureAdapter,projectCredentialReceipt} from './credential-naming.mjs';
const id='ucli.credential.name';
const receipt={
  schema_version:1,recommended_entry_name:'Example Service — API Token — Read Only',
  purpose_code:'api-token',independent_recovery_review_required:false,
  guidance:[
    'Use an existing verified entry when updating a credential.',
    'Enter secret values privately in an approved vault or protected interface.',
    'Keep vault-unlock and disaster-recovery credentials independently accessible.',
    'This validates label shape only, not whether input is sensitive.'
  ],
  vault_accessed:false,credential_created:false
};
const body=x=>JSON.stringify(x,null,2).replace(/—/g,'\\u2014')+'\n';
const now='2026-12-06T14:00:00.000Z';
function harness(options={},meshPermit=()=>true){
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createCredentialFixtureAdapter({transport:()=>body(receipt),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('fixed receipt projects status only',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
});
test('independent grants deny before transport',async()=>{
  let calls=0;const transport=()=>{calls++;return body(receipt);};
  for(const field of ['permit','privacyPermit','securityPermit']){
    for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
      assert.equal((await read(harness({transport,[field]:deny}))).error.code,'denied');
  }
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('private labels, extra fields, duplicate keys and false claims fail closed',async()=>{
  for(const raw of [body({...receipt,recommended_entry_name:'synthetic-private-marker'}),body({...receipt,private:'synthetic-private-marker'}),body({...receipt,vault_accessed:true}),body({...receipt,credential_created:true}),body(receipt).replace('"schema_version": 1','"schema_version": 1, "schema_version": 1'),body(receipt)+'\n','x'.repeat(2049),null]){
    assert.throws(()=>projectCredentialReceipt(raw));
    const result=await read(harness({transport:()=>raw}));
    assert.equal(result.ok,false);assert.equal(JSON.stringify(result).includes('synthetic-private-marker'),false);
  }
});
test('MCP input cannot select service, purpose, scope or executable',async()=>{
  let calls=0;
  const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);return body(receipt);}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  for(const input of [{service:'private'},{purpose:'password'},{scope:'private'},{command:'private'}])
    assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal(calls,0);
  const x=await bridge.callTool(tool,{},{});assert.equal(JSON.parse(x.content[0].text).state,'ok');
  assert.equal(JSON.stringify(x).includes('Example Service'),false);assert.equal(calls,1);
});
test('revocation, outage and recovery',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt);}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;assert.equal((await read(h)).ok,true);
  allow=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createCredentialFixtureAdapter({get transport(){throw Error('must not invoke');}}));
});
test('late authorization does not start transport',async()=>{
  let release,calls=0;const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(receipt);}});
  assert.equal((await read(h)).error.code,'timed_out');release(true);
  await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});
