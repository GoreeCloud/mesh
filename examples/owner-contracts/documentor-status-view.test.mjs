import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {projectStatus,renderDocumentorStatus} from './documentor-status-view.mjs';
const now=Date.parse('2026-12-09T00:00:05.000Z');
const status=(state='ok',offset=0)=>({ok:true,kind:'synthetic_result',capabilityId:'documentor.metadata.status',evidence_status:'prototype',data:{state,observed_at:new Date(now+offset).toISOString()}});
test('fresh result uses explicitly scoped text, stale result replaces success',()=>{
  assert.deepEqual(projectStatus(status(),now),{state:'healthy',label:'Synthetic metadata structure valid'});
  assert.equal(projectStatus(status('degraded'),now).state,'degraded');
  assert.equal(projectStatus(status('ok',-5001),now).state,'stale');
  assert.equal(projectStatus(status('ok',1),now).state,'unknown');
});
test('denial, failure, timeout and unsupported have distinct textual feedback',()=>{
  for(const [code,state] of Object.entries({denied:'permission-denied',unavailable:'error',timed_out:'timed-out',unsupported:'unknown',invalid_response:'error'})){
    const v=projectStatus({ok:false,error:{code}},now);
    assert.equal(v.state,state);assert.ok(v.label.startsWith('Metadata '));
  }
});
test('unexpected fields and getters fail closed without data disclosure',()=>{
  let invoked=false;
  const inputs=[{...status(),secret:'private'}, {...status(),data:{...status().data,path:'private.md'}}, {...status(),capabilityId:'other.status'}, {...status(),evidence_status:'production'},
    {ok:false,error:{code:'denied',detail:'private'}}, {get ok(){invoked=true;return true;},data:status().data},
    {ok:true,data:{state:'healthy',observed_at:status().data.observed_at}},null,
    {ok:false,error:{code:'__proto__'}}];
  for(const v of inputs)assert.deepEqual(projectStatus(v,now),{state:'unknown',label:'Metadata status unknown'});
  assert.equal(invoked,false);
});
test('renderer delegates to shared GC UI status/async primitives only',()=>{
  const doc={};
  const ui={createStatusIndicator:(v,d)=>{assert.equal(d,doc);return ['indicator',v];},
    createAsyncFeedback:(v,d)=>{assert.equal(d,doc);return ['async',v];}};
  assert.equal(renderDocumentorStatus(ui,doc,status(),now)[0],'indicator');
  assert.equal(renderDocumentorStatus(ui,doc,{ok:false,error:{code:'denied'}},now)[0],'async');
  assert.equal(renderDocumentorStatus(ui,doc,status('ok',-6000),now)[1].state,'stale');
});

test('actual harness result passes exact envelope boundary',async()=>{
  const id='documentor.metadata.status';
  const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:{authorize:()=>true,readStatus:()=>status().data}},meshPermit:()=>true});
  const result=await harness.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
  assert.equal(projectStatus(result,now).state,'healthy');
});
