import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createGithubDoctorFixtureAdapter,projectGithubDoctorReceipt} from './github-doctor.mjs';
const id='ucli.github.doctor', now='2026-12-06T21:00:00.000Z';
const receipt=(ready=true)=>({schema_version:1,github_cli_ready:ready,vault_adapter_qualified:false,
  remote_execution_allowed:false,persistent_authentication:false,credential_accessed:false});
const body=x=>JSON.stringify(x,null,2)+'\n';
function harness(options={},meshPermit=()=>true){
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',
    capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createGithubDoctorFixtureAdapter({transport:()=>body(receipt()),permit:()=>true,
      privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('canonical ready and not-ready projections are synthetic only',async()=>{
  assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
  assert.deepEqual((await read(harness({transport:()=>body(receipt(false))}))).data,{state:'degraded',observed_at:now});
});
test('all four permission gates deny before transport',async()=>{
  let calls=0;const transport=()=>{calls++;return body(receipt());};
  for(const k of ['permit','privacyPermit','securityPermit'])
    for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
      assert.equal((await read(harness({transport,[k]:deny}))).error.code,'denied');
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('reject credential fields, contradictory flags, duplicate keys, malformed and oversized receipts',async()=>{
  const r=receipt();
  const invalid=[body({...r,credential:'SYNTHETIC_PRIVATE'}),body({...r,credential_accessed:true}),
    body({...r,persistent_authentication:true}),body({...r,vault_adapter_qualified:true}),
    body({...r,remote_execution_allowed:true}),body({...r,github_cli_ready:1}),body({...r,schema_version:2}),
    body(r).replace('"credential_accessed": false','"credential_accessed": false, "credential_accessed": false'),
    body(r)+'\n','x'.repeat(513),null,'{}'];
  for(const raw of invalid){
    assert.throws(()=>projectGithubDoctorReceipt(raw));
    const result=await read(harness({transport:()=>raw}));
    assert.equal(result.ok,false);assert.equal(JSON.stringify(result).includes('SYNTHETIC_PRIVATE'),false);
  }
});
test('bridge denies credential, item, command, host and verify inputs; projection only',async()=>{
  let calls=0;
  const h=harness({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(),['signal','tool']);assert.equal(p.tool,id);return body(receipt());}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  for(const args of [{itemId:'synthetic'},{token:'synthetic'},{command:'verify-vault'},{host:'synthetic'},{actor:'fixture.admin'}])
    assert.equal((await bridge.callTool(tool,args,{})).isError,true);
  assert.equal((await bridge.callTool('mesh__ucli_github_verify_vault__status_read',{},{})).isError,true);
  assert.equal(calls,0);
  const x=await bridge.callTool(tool,{},{});assert.deepEqual(JSON.parse(x.content[0].text),
    {evidence_status:'prototype',environment:'synthetic-local-only',state:'ok',observed_at:now});
  assert.equal(calls,1);
});
test('outage recovery, revocation, late permit and accessor rejection',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt());}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;assert.equal((await read(h)).ok,true);
  allow=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createGithubDoctorFixtureAdapter({get transport(){throw Error('must not invoke');}}));
  let release,late=0;const hold=new Promise(r=>release=r);
  const q=harness({permit:()=>hold,transport:()=>{late++;return body(receipt());}});
  assert.equal((await read(q)).error.code,'timed_out');release(true);
  await new Promise(r=>setImmediate(r));assert.equal(late,0);
});
