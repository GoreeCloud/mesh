import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createSyntheticHarness, CONTRACT_VERSION } from '../synthetic/harness.mjs';
import { createSyntheticMcpToolBridge } from '../synthetic/mcp-tool-bridge.mjs';
import { createDocumentorFormatsFixtureAdapter } from './documentor-formats.mjs';

const raw=readFileSync(new URL('./documentor-formats-v0251.jsonl',import.meta.url),'utf8');
const now='2026-12-02T14:00:00.000Z';
const id='documentor.formats';
function harness(options,meshPermit=()=>true) {
  return createSyntheticHarness({
    manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[
      {id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createDocumentorFormatsFixtureAdapter({clock:()=>now,privacyPermit:()=>true,securityPermit:()=>true,...options})},
    meshPermit,timeoutMs:150,
  });
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});

test('Documentor pinned formats exchange through existing Mesh harness/bridge, minimized',async()=>{
  let calls=0;
  const h=harness({permit:()=>true,transport:({tool,signal})=>{calls++;assert.equal(tool,'document_formats');assert.equal(signal.aborted,false);return raw;}});
  const result=await read(h);
  assert.equal(result.ok,true);
  assert.deepEqual(result.data,{state:'ok',observed_at:now});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0];
  assert.equal(tool.name,'mesh__documentor_formats__status_read');
  const reply=await bridge.callTool(tool.name,{},{});
  const projected=JSON.parse(reply.content[0].text);
  assert.equal(projected.state,'ok');
  assert.equal(projected.evidence_status,'prototype');
  assert.equal(JSON.stringify(reply).includes('0.25.1'),false);
  assert.equal(calls,2);
  assert.equal((await bridge.callTool(tool.name,{path:'sample.md'},{})).isError,true);
  assert.equal(calls,2);
});
test('Documentor Mesh/local owner grants fail closed before transport',async()=>{
  let calls=0;const transport=()=>{calls++;return raw;};
  for(const permit of [undefined,()=>false,()=>1,()=>{throw Error('private');}]){
    const h=harness({transport,...(permit?{permit}:{})});
    assert.equal((await read(h)).error.code,'denied');
  }
  assert.equal((await read(harness({transport,permit:()=>true},()=>false))).error.code,'denied');
  assert.equal(calls,0);
});
test('Documentor format mismatch, duplicate fields, excess, private data, malformed replies denied',async()=>{
  for(const body of [raw.replace('0.25.1','0.26.0'),raw+'\n',raw.replace('"id":2','"id":2,"id":2'),raw.replace('"version":"0.25.1"','"version":"0.25.1","secret":"private"'),'x'.repeat(9000),null,{}]){
    const result=await read(harness({permit:()=>true,transport:()=>body}));
    assert.equal(result.ok,false);
    assert.equal(JSON.stringify(result).includes('private'),false);
  }
  const result=await read(harness({permit:()=>true,transport:()=>{throw Error('private');}}));
  assert.equal(result.ok,false);
  assert.equal(JSON.stringify(result).includes('private'),false);
});
test('Documentor rejects accessor options and cancelled context',async()=>{
  let calls=0;
  assert.throws(()=>createDocumentorFormatsFixtureAdapter({get transport(){calls++;return ()=>raw;}}));
  const adapter=createDocumentorFormatsFixtureAdapter({permit:()=>true,transport:()=>{calls++;return raw;}});
  const ctl=new AbortController();ctl.abort();
  assert.equal(await adapter.authorize('fixture.reader',id,{signal:ctl.signal}),false);
  await assert.rejects(()=>adapter.readStatus({signal:ctl.signal}));
  assert.equal(calls,0);
});
