import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createCapabilitySummaryFixtureAdapter,projectCapabilitySummaryReceipt} from './capability-summary.mjs';
const id='ucli.capability.summary';
const receipt={"schema_version": 1, "kind": "public-static-capability-summary", "owner": "GoreeCloud/UCLI-tools", "ucli_version": "0.1.0-alpha.1", "registered_descriptors": 43, "core_command_leaves": 41, "module_entry_points": 2, "by_group": {"adm": 1, "capability": 6, "credential": 1, "crypto": 5, "documentor": 1, "file": 10, "fleet": 9, "network": 1, "package": 1, "system": 3, "text": 3, "wiki": 2}, "by_risk": {"explicit-write": 7, "local-compute": 3, "local-read": 25, "module-mixed": 3, "public-metadata": 5}, "by_platform": {"linux-amd64": 9, "linux-only": 4, "module-specific": 2, "supported-hosts": 28}, "by_mesh_state": {"development-qualified": 7, "required-unqualified": 36}, "production_authorized_descriptors": 0, "remote_execution_allowed_descriptors": 0, "installed_state_assessed": false, "module_internal_commands_counted": false, "release_readiness_assessed": false};
const body=x=>JSON.stringify(x,null,2)+'\n';
const now='2026-12-08T20:00:00.000Z';
function harness(options={},meshPermit=()=>true){
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createCapabilitySummaryFixtureAdapter({transport:()=>body(receipt),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('pinned summary projects status only; not operational qualification',async()=>{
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
    body({...receipt,registered_descriptors:44}),body({...receipt,production_authorized_descriptors:1}),
    body({...receipt,remote_execution_allowed_descriptors:1}),body({...receipt,installed_state_assessed:true}),
    body({...receipt,by_mesh_state:{'development-qualified':43}}),
    body(receipt).replace('"schema_version": 1','"schema_version": 1, "schema_version": 1'),
    body(receipt)+'\n','x'.repeat(2049),null]){
    assert.throws(()=>projectCapabilitySummaryReceipt(raw));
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
  for(const s of ['registered_descriptors','by_group','by_mesh_state','production_authorized_descriptors'])assert.equal(JSON.stringify(x).includes(s),false);
  assert.equal(calls,1);
});
test('revocation, outage and recovery',async()=>{
  let allow=true,available=false,calls=0;
  const h=harness({permit:()=>allow,transport:()=>{calls++;if(!available)throw Error('private');return body(receipt);}});
  assert.equal((await read(h)).error.code,'unavailable');available=true;assert.equal((await read(h)).ok,true);
  allow=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
  assert.throws(()=>createCapabilitySummaryFixtureAdapter({get transport(){throw Error('must not invoke');}}));
});
test('late authorization does not start transport',async()=>{
  let release,calls=0;const hold=new Promise(r=>release=r);
  const h=harness({permit:()=>hold,transport:()=>{calls++;return body(receipt);}});
  assert.equal((await read(h)).error.code,'timed_out');release(true);
  await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});
